"""Multi-agent copy-deploy with manifest tracking (no symlinks).

Main library: ~/.cursor/skills
Targets: cursor (identity), claude, agents, codex (never .system)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

from jskill.config import Paths
from jskill.copyutil import copy_skill_tree, remove_tree
from jskill.models import DeployManifest
from jskill.registry import (
    compute_checksum,
    enabled_skill_names,
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
    utc_now_iso,
)
from jskill.safety import (
    SafetyError,
    assert_not_backup,
    assert_not_codex_system,
    assert_under_root,
    confirm_destructive,
    detect_self_referential_symlink,
    is_codex_system_path,
)
from jskill.store import load_deploy_manifest, save_deploy_manifest


@dataclass
class DeployAction:
    agent: str
    skill: str
    action: str  # CREATE | UNCHANGED | UPDATED | CONFLICT | SKIP | BLOCKED | SOURCE
    src: str
    dest: str
    reason: Optional[str] = None
    source_checksum: Optional[str] = None
    dest_checksum: Optional[str] = None


@dataclass
class DeployPlan:
    dry_run: bool
    actions: List[DeployAction] = field(default_factory=list)
    blocked_targets: List[str] = field(default_factory=list)
    force: bool = False

    def actionable(self) -> List[DeployAction]:
        wanted = {"CREATE", "UPDATED"}
        if self.force:
            wanted.add("CONFLICT")
        return [a for a in self.actions if a.action in wanted]

    @property
    def copy_count(self) -> int:
        """Backward-compatible count of actions that would copy files."""
        return len(self.actionable())


def _target_usable(target: Path, skill_root: Path, agent: str) -> tuple[bool, str]:
    """Cursor may equal skill_root (SOURCE). Other symlink targets are blocked."""
    if agent == "cursor":
        return True, ""
    if target.is_symlink():
        try:
            link = os.readlink(target)
            resolved = str(target.resolve())
        except OSError as exc:
            return False, f"symlink unreadable: {exc}"
        return (
            False,
            f"target is symlink -> {link} (resolved {resolved}); "
            "copy-deploy will not replace symlinks / change topology",
        )
    if target.exists() and not target.is_dir():
        return False, "target exists but is not a directory"
    try:
        if (
            agent != "cursor"
            and target.exists()
            and target.resolve() == skill_root.resolve()
        ):
            return False, "target resolves to skill root (refusing in-place copy)"
    except OSError:
        pass
    return True, ""


def _classify_dest(
    src: Path,
    dest: Path,
    *,
    source_checksum: Optional[str],
    prev_source_checksum: Optional[str],
    force: bool,
) -> tuple[str, Optional[str], str]:
    """Return (action, dest_checksum, reason)."""
    if not dest.exists():
        return "CREATE", None, "destination missing"
    if dest.is_symlink():
        return "BLOCKED", None, "destination is a symlink"
    dest_cs = compute_checksum(dest)
    if source_checksum and dest_cs == source_checksum:
        return "UNCHANGED", dest_cs, "checksum matches source"
    if prev_source_checksum and dest_cs == prev_source_checksum:
        return "UPDATED", dest_cs, "target matches previous deploy; source changed"
    if prev_source_checksum and dest_cs and dest_cs != prev_source_checksum:
        return (
            "CONFLICT",
            dest_cs,
            "target content differs from last deployed checksum (local target edits?)",
        )
    # No prior manifest: treat mismatch as UPDATED (will overwrite with confirm).
    if source_checksum and dest_cs and dest_cs != source_checksum:
        return "UPDATED", dest_cs, "destination differs from source"
    return "UPDATED", dest_cs, "destination exists"


def build_deploy_plan(
    paths: Paths,
    *,
    dry_run: bool = True,
    only: Optional[List[str]] = None,
    targets: Optional[List[str]] = None,
    force: bool = False,
) -> DeployPlan:
    """Plan copy-deploy actions (read-only)."""
    plan = DeployPlan(dry_run=dry_run, force=force)
    skill_root = paths.skill_root
    db = load_registry(paths.registry_path)
    manifest = load_deploy_manifest(paths.deploy_manifest_path)

    records = scan_all(skill_root)
    names = [r.name for r in records if r.has_skill_md and not r.is_symlink]
    names = [
        n
        for n in names
        if not (
            (skill_root / n).is_symlink()
            and detect_self_referential_symlink(skill_root / n, skill_root)
        )
    ]
    if only:
        only_set = set(only)
        names = [n for n in names if n in only_set]

    deploy_names = enabled_skill_names(db, names)
    checksums = {
        r.name: r.checksum
        for r in records
        if r.name in deploy_names
    }

    agent_map = paths.deploy_targets
    selected_agents = list(targets) if targets else list(agent_map.keys())
    for agent in selected_agents:
        if agent not in agent_map:
            plan.blocked_targets.append(f"{agent}: unknown target")
            continue
        target = agent_map[agent]
        assert_not_codex_system(target, paths, action="deploy into")
        # Codex root itself is OK; .system children are not destinations.
        if agent == "codex":
            assert_not_backup(target, paths, action="deploy into")

        ok, reason = _target_usable(target, skill_root, agent)
        if not ok:
            plan.blocked_targets.append(f"{agent}: {target} ({reason})")
            for skill_name in deploy_names:
                plan.actions.append(
                    DeployAction(
                        agent=agent,
                        skill=skill_name,
                        action="BLOCKED",
                        src=str(skill_root / skill_name),
                        dest=str(target / skill_name),
                        reason=reason,
                        source_checksum=checksums.get(skill_name),
                    )
                )
            continue

        # Cursor is the main library — mark as SOURCE (already present).
        if agent == "cursor":
            for skill_name in deploy_names:
                src = skill_root / skill_name
                plan.actions.append(
                    DeployAction(
                        agent=agent,
                        skill=skill_name,
                        action="SOURCE",
                        src=str(src),
                        dest=str(src),
                        reason="cursor is the main skill library",
                        source_checksum=checksums.get(skill_name),
                        dest_checksum=checksums.get(skill_name),
                    )
                )
            continue

        prev_target = manifest.targets.get(agent, {})
        for skill_name in deploy_names:
            src = skill_root / skill_name
            dest = target / skill_name
            # Never write into .system even if somehow named that way.
            if is_codex_system_path(dest, paths) or skill_name == ".system":
                plan.actions.append(
                    DeployAction(
                        agent=agent,
                        skill=skill_name,
                        action="BLOCKED",
                        src=str(src),
                        dest=str(dest),
                        reason="Codex .system is protected",
                        source_checksum=checksums.get(skill_name),
                    )
                )
                continue

            prev = prev_target.get(skill_name) or {}
            action, dest_cs, why = _classify_dest(
                src,
                dest,
                source_checksum=checksums.get(skill_name),
                prev_source_checksum=prev.get("source_checksum"),
                force=force,
            )
            plan.actions.append(
                DeployAction(
                    agent=agent,
                    skill=skill_name,
                    action=action,
                    src=str(src),
                    dest=str(dest),
                    reason=why,
                    source_checksum=checksums.get(skill_name),
                    dest_checksum=dest_cs,
                )
            )

        # Disabled skills noted as SKIP.
        for skill_name in names:
            st = (db.skills.get(skill_name) or {}).get("status", "enabled")
            if st == "disabled":
                plan.actions.append(
                    DeployAction(
                        agent=agent,
                        skill=skill_name,
                        action="SKIP",
                        src=str(skill_root / skill_name),
                        dest=str(target / skill_name),
                        reason="disabled in registry",
                    )
                )

    return plan


def apply_deploy(
    paths: Paths,
    plan: DeployPlan,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> DeployPlan:
    """Execute CREATE/UPDATED (and CONFLICT if force)."""
    if plan.dry_run:
        raise SafetyError("Refusing apply on a dry-run plan; rebuild with dry_run=False")

    # Blocked entire targets (symlink topology) prevent apply for those agents.
    hard_blocks = [
        a for a in plan.actions if a.action == "BLOCKED" and a.agent != "codex"
    ]
    # Allow partial apply: only refuse if user selected only blocked targets with work.
    # Always allow recording cursor SOURCE entries.
    _record_source_manifest(paths, plan)

    actions = plan.actionable()
    blocked_agents: Set[str] = set()
    for b in plan.blocked_targets:
        agent = b.split(":", 1)[0]
        blocked_agents.add(agent)
    actions = [a for a in actions if a.agent not in blocked_agents]

    if not actions:
        if plan.blocked_targets:
            raise SafetyError(
                "Deploy blocked for one or more targets:\n  - "
                + "\n  - ".join(plan.blocked_targets)
            )
        return plan

    lines = [f"{a.action} {a.skill} -> {a.dest}" for a in actions]
    if not confirm_destructive(
        "Apply copy-deploy to agent skill directories?",
        lines,
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Deploy aborted by user")

    db = load_registry(paths.registry_path)
    records = scan_all(paths.skill_root)
    db = merge_scan_into_registry(db, records, paths.skill_root)
    manifest = load_deploy_manifest(paths.deploy_manifest_path)

    for action in actions:
        src = Path(action.src)
        dest = Path(action.dest)
        agent_root = paths.deploy_targets[action.agent]

        assert_not_codex_system(dest, paths, action="deploy write")
        if action.agent != "codex":
            assert_not_backup(dest, paths, action="deploy write")
        assert_under_root(dest, agent_root, action="deploy write")
        # Extra: never under .system
        if is_codex_system_path(dest, paths):
            raise SafetyError(f"Refusing deploy into Codex .system: {dest}")

        if dest.is_symlink():
            raise SafetyError(f"Refusing to overwrite symlink dest: {dest}")

        if dest.exists():
            remove_tree(dest)
        agent_root.mkdir(parents=True, exist_ok=True)
        # For Codex, ensure we don't create .system.
        if action.agent == "codex" and dest.name == ".system":
            raise SafetyError("Refusing to create .system via deploy")
        copy_skill_tree(src, dest)

        now = utc_now_iso()
        manifest.targets.setdefault(action.agent, {})[action.skill] = {
            "path": str(dest),
            "checksum": compute_checksum(dest),
            "source_checksum": action.source_checksum,
            "installed_at": now,
        }
        entry = db.skills.setdefault(action.skill, {"name": action.skill})
        targets = list(entry.get("installed_targets") or [])
        if action.agent not in targets:
            targets.append(action.agent)
        entry["installed_targets"] = targets

    # Record cursor SOURCE entries in manifest.
    for action in plan.actions:
        if action.action == "SOURCE":
            manifest.targets.setdefault("cursor", {})[action.skill] = {
                "path": action.dest,
                "checksum": action.source_checksum,
                "source_checksum": action.source_checksum,
                "installed_at": utc_now_iso(),
            }
            entry = db.skills.setdefault(action.skill, {"name": action.skill})
            targets = list(entry.get("installed_targets") or [])
            if "cursor" not in targets:
                targets.append("cursor")
            entry["installed_targets"] = targets

    save_deploy_manifest(paths.deploy_manifest_path, manifest)
    save_registry(paths.registry_path, db)
    return plan


def _record_source_manifest(paths: Paths, plan: DeployPlan) -> None:
    """When only SOURCE/UNCHANGED, still refresh cursor manifest + registry targets."""
    manifest = load_deploy_manifest(paths.deploy_manifest_path)
    db = load_registry(paths.registry_path)
    changed = False
    for action in plan.actions:
        if action.action != "SOURCE":
            continue
        manifest.targets.setdefault("cursor", {})[action.skill] = {
            "path": action.dest,
            "checksum": action.source_checksum,
            "source_checksum": action.source_checksum,
            "installed_at": utc_now_iso(),
        }
        entry = db.skills.setdefault(action.skill, {"name": action.skill})
        targets = list(entry.get("installed_targets") or [])
        if "cursor" not in targets:
            targets.append("cursor")
            entry["installed_targets"] = targets
        changed = True
    if changed:
        save_deploy_manifest(paths.deploy_manifest_path, manifest)
        save_registry(paths.registry_path, db)
