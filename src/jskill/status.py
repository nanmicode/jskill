"""Aggregate status across skill root, deploy targets, checks, audit, collections."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from jskill.audit import audit_paths, summarize_findings
from jskill.config import Paths
from jskill.ops.check import check_all, summarize_checks
from jskill.registry import iter_skill_entries, load_registry, scan_all
from jskill.safety import detect_self_referential_symlink
from jskill.store import load_collections, load_deploy_manifest


@dataclass
class AgentSkillView:
    label: str
    path: str
    kind: str  # real_dir | symlink | missing
    link_target: Optional[str] = None
    resolved: Optional[str] = None
    skill_count: int = 0
    manifest_count: int = 0
    notes: List[str] = field(default_factory=list)


@dataclass
class StatusReport:
    skill_root: str
    main_count: int
    agents: Dict[str, AgentSkillView]
    codex_user_count: int
    codex_system_count: int
    registry_path: str
    registry_entries: int
    updates_available: int = 0
    local_changed: int = 0
    audit_counts: Dict[str, int] = field(default_factory=dict)
    collection_count: int = 0
    last_backup: Optional[str] = None
    inconsistencies: List[str] = field(default_factory=list)


def _count_skills(root: Path) -> int:
    if not root.exists():
        return 0
    try:
        resolved = root.resolve()
    except OSError:
        return 0
    count = 0
    for entry in iter_skill_entries(resolved):
        if entry.name == ".kits":
            continue
        if entry.is_symlink() and detect_self_referential_symlink(entry, resolved):
            continue
        if entry.is_dir() and not entry.is_symlink() and (entry / "SKILL.md").is_file():
            count += 1
        elif entry.is_dir() and not entry.is_symlink() and (entry / "skill.md").is_file():
            count += 1
    return count


def _count_codex_system(system: Path) -> int:
    if not system.is_dir():
        return 0
    return sum(1 for c in system.iterdir() if c.is_dir() and not c.name.startswith("."))


def _count_codex_user(codex_skills: Path) -> int:
    if not codex_skills.is_dir():
        return 0
    n = 0
    for child in codex_skills.iterdir():
        if child.name == ".system" or child.name.startswith("."):
            continue
        if child.is_dir() or child.is_symlink():
            n += 1
    return n


def _agent_view(label: str, path: Path, skill_root: Path, manifest_count: int) -> AgentSkillView:
    view = AgentSkillView(
        label=label, path=str(path), kind="missing", manifest_count=manifest_count
    )
    if path.is_symlink():
        view.kind = "symlink"
        try:
            view.link_target = os.readlink(path)
            view.resolved = str(path.resolve())
        except OSError as exc:
            view.notes.append(f"symlink resolve error: {exc}")
        view.skill_count = _count_skills(path)
        try:
            if path.resolve() == skill_root.resolve():
                view.notes.append("resolves to main skill root (shared via symlink)")
        except OSError:
            pass
        return view
    if path.is_dir():
        view.kind = "real_dir"
        view.skill_count = _count_skills(path)
        return view
    return view


def build_status(paths: Paths, *, deep: bool = True) -> StatusReport:
    """Build status overview. ``deep`` runs check+audit summaries (read-only)."""
    main_count = _count_skills(paths.skill_root)
    manifest = load_deploy_manifest(paths.deploy_manifest_path)
    agents = {
        "cursor": _agent_view(
            "cursor",
            paths.skill_root,
            paths.skill_root,
            len(manifest.targets.get("cursor", {})),
        ),
        "claude": _agent_view(
            "claude",
            paths.claude_skills,
            paths.skill_root,
            len(manifest.targets.get("claude", {})),
        ),
        "agents": _agent_view(
            "agents",
            paths.agents_skills,
            paths.skill_root,
            len(manifest.targets.get("agents", {})),
        ),
        "codex": _agent_view(
            "codex",
            paths.codex_skills,
            paths.skill_root,
            len(manifest.targets.get("codex", {})),
        ),
    }
    agents["cursor"].notes.append("V1 physical skill root (main library)")
    agents["codex"].notes.append(".system is protected / never modified")

    codex_user = _count_codex_user(paths.codex_skills)
    codex_system = _count_codex_system(paths.codex_system)
    # Prefer filesystem count for Codex user skills when present.
    agents["codex"].skill_count = codex_user

    db = load_registry(paths.registry_path)
    collections = load_collections(paths.collections_path)

    inconsistencies: List[str] = []
    skills_link = paths.skill_root / "skills"
    if skills_link.is_symlink() and detect_self_referential_symlink(
        skills_link, paths.skill_root
    ):
        inconsistencies.append(
            f"CRITICAL: self-referential symlink at {skills_link}"
        )

    for key in ("claude", "agents"):
        if agents[key].kind == "symlink":
            inconsistencies.append(
                f"{key}: path is symlink to main library; copy-deploy --apply is blocked"
            )

    scanned = {r.name for r in scan_all(paths.skill_root) if r.has_skill_md}
    registered = set(db.skills.keys())
    only_fs = sorted(scanned - registered)
    only_reg = sorted(registered - scanned)
    if only_fs:
        inconsistencies.append(
            f"registry missing {len(only_fs)} scanned skill(s); run list/audit to refresh"
        )
    if only_reg:
        inconsistencies.append(
            f"registry has {len(only_reg)} stale skill(s) not on disk"
        )

    updates_available = 0
    local_changed = 0
    audit_counts: Dict[str, int] = {}
    if deep:
        # Check is read-only; may hit network for git remotes.
        try:
            results = check_all(paths)
            summary = summarize_checks(results)
            updates_available = summary.get("UPDATE_AVAILABLE", 0)
            local_changed = summary.get("LOCAL_CHANGED", 0)
        except Exception:  # noqa: BLE001 — status must still render
            inconsistencies.append("check summary unavailable")
        try:
            findings = audit_paths(paths)
            audit_counts = summarize_findings(findings)
        except Exception:  # noqa: BLE001
            inconsistencies.append("audit summary unavailable")

    return StatusReport(
        skill_root=str(paths.skill_root),
        main_count=main_count,
        agents=agents,
        codex_user_count=codex_user,
        codex_system_count=codex_system,
        registry_path=str(paths.registry_path),
        registry_entries=len(db.skills),
        updates_available=updates_available,
        local_changed=local_changed,
        audit_counts=audit_counts,
        collection_count=len(collections.collections),
        last_backup=db.last_backup,
        inconsistencies=inconsistencies,
    )
