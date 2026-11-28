"""Update installed skills from recorded git sources with rollback safety."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from jskill.config import Paths
from jskill.copyutil import copy_skill_tree, remove_tree
from jskill.gitutil import git_clone_shallow, git_current_branch, git_rev_parse, parse_source
from jskill.models import CheckState
from jskill.ops.add import _resolve_skill_source
from jskill.ops.check import check_skill, is_tracked_entry
from jskill.registry import (
    compute_checksum,
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
    utc_now_iso,
)
from jskill.safety import SafetyError, assert_not_codex_system, assert_under_root, confirm_destructive


@dataclass
class UpdatePlanItem:
    name: str
    state: str
    source: str
    repository: Optional[str] = None
    local_commit: Optional[str] = None
    remote_commit: Optional[str] = None
    action: str = "skip"  # update | skip | blocked
    reason: str = ""


@dataclass
class UpdatePlan:
    dry_run: bool
    items: List[UpdatePlanItem] = field(default_factory=list)
    force: bool = False


def build_update_plan(
    paths: Paths,
    names: Optional[List[str]] = None,
    *,
    dry_run: bool = True,
    force: bool = False,
) -> UpdatePlan:
    """Plan updates (read-only)."""
    db = load_registry(paths.registry_path)
    targets = names or sorted(db.skills.keys())
    plan = UpdatePlan(dry_run=dry_run, force=force)

    for name in targets:
        entry = db.skills.get(name)
        if entry is None:
            plan.items.append(
                UpdatePlanItem(
                    name=name,
                    state=CheckState.LOCAL_ONLY.value,
                    source="",
                    action="skip",
                    reason="not in registry",
                )
            )
            continue

        # Updates require an explicit tracked baseline.
        if not is_tracked_entry(entry):
            plan.items.append(
                UpdatePlanItem(
                    name=name,
                    state=CheckState.UNTRACKED.value
                    if (entry.get("repository") or parse_source(str(entry.get("source") or "")).repository)
                    else CheckState.LOCAL_ONLY.value,
                    source=str(entry.get("source") or ""),
                    repository=entry.get("repository"),
                    action="blocked",
                    reason=f"Run jskill track {name} first.",
                )
            )
            continue

        result = check_skill(paths, name, entry)
        item = UpdatePlanItem(
            name=name,
            state=result.state,
            source=result.source,
            repository=result.repository,
            local_commit=result.local_commit,
            remote_commit=result.remote_commit,
        )
        if result.state == CheckState.UPDATE_AVAILABLE.value:
            item.action = "update"
            item.reason = result.message
        elif result.state == CheckState.LOCAL_CHANGED.value:
            if force:
                item.action = "update"
                item.reason = "LOCAL_CHANGED but --force set; will overwrite local edits"
            else:
                item.action = "blocked"
                item.reason = "LOCAL_CHANGED — pass --force to overwrite local edits"
        elif result.state == CheckState.UP_TO_DATE.value:
            item.action = "skip"
            item.reason = "already up to date"
        elif result.state == CheckState.UNTRACKED.value:
            item.action = "blocked"
            item.reason = f"Run jskill track {name} first."
        else:
            item.action = "skip"
            item.reason = result.message or result.state
        plan.items.append(item)
    return plan


def _fetch_remote_skill(
    repository: str,
    selected_skill: Optional[str],
    dest_name: str,
    work: Path,
) -> tuple[Path, Optional[str], Optional[str]]:
    """Clone remote and resolve skill dir. Returns (skill_dir, commit, branch)."""
    clone = work / "repo"
    git_clone_shallow(repository, clone)
    commit = git_rev_parse(clone)
    branch = git_current_branch(clone)
    skill_dir, _ = _resolve_skill_source(
        clone, skill=selected_skill, name=dest_name
    )
    return skill_dir, commit, branch


def apply_update(
    paths: Paths,
    plan: UpdatePlan,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> List[str]:
    """Apply planned updates with backup+swap rollback. Returns updated names."""
    if plan.dry_run:
        raise SafetyError("Refusing apply on dry-run plan")

    to_update = [i for i in plan.items if i.action == "update"]
    if not to_update:
        return []

    lines = []
    for i in to_update:
        lines.append(
            f"{i.name}: {i.local_commit or '?'} -> {i.remote_commit or '?'} ({i.reason})"
        )
        if i.state == CheckState.LOCAL_CHANGED.value:
            lines.append(f"  WARNING: overwriting local changes for {i.name}")

    if not confirm_destructive(
        "Apply skill updates?",
        lines,
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Update aborted by user")

    updated: List[str] = []
    db = load_registry(paths.registry_path)

    for item in to_update:
        entry = db.skills.get(item.name) or {}
        parsed = parse_source(entry.get("source") or item.source)
        repository = entry.get("repository") or parsed.repository or item.repository
        if not repository:
            raise SafetyError(f"No repository for {item.name}")

        selected = parsed.selected_skill or (entry.get("metadata") or {}).get(
            "selected_skill"
        )
        dest = paths.skill_root / item.name
        assert_not_codex_system(dest, paths, action="update")
        assert_under_root(dest, paths.skill_root, action="update")

        work = Path(tempfile.mkdtemp(prefix="jskill-update-"))
        backup = work / "backup"
        staging = work / "staging"
        try:
            # Fetch new content first — failure leaves current skill intact.
            try:
                skill_src, commit, branch = _fetch_remote_skill(
                    repository, selected, item.name, work
                )
            except Exception as exc:  # noqa: BLE001
                raise SafetyError(
                    f"Update fetch failed for {item.name}; current version kept: {exc}"
                ) from exc

            staging.mkdir()
            copy_skill_tree(skill_src, staging)
            new_checksum = compute_checksum(staging)
            if not (staging / "SKILL.md").is_file() and not (staging / "skill.md").is_file():
                raise SafetyError(
                    f"Fetched update for {item.name} has no SKILL.md; aborting"
                )

            # Swap with backup for rollback.
            if dest.exists():
                shutil.move(str(dest), str(backup))
            try:
                shutil.move(str(staging), str(dest))
            except Exception as exc:  # noqa: BLE001
                if backup.exists() and not dest.exists():
                    shutil.move(str(backup), str(dest))
                raise SafetyError(
                    f"Update swap failed for {item.name}; attempted rollback: {exc}"
                ) from exc

            # Registry sync.
            records = scan_all(paths.skill_root)
            db = merge_scan_into_registry(db, records, paths.skill_root)
            now = utc_now_iso()
            db.skills[item.name]["source"] = entry.get("source") or item.source
            db.skills[item.name]["repository"] = repository
            db.skills[item.name]["source_type"] = "git"
            db.skills[item.name]["commit"] = commit
            db.skills[item.name]["branch"] = branch
            db.skills[item.name]["tracked"] = True
            db.skills[item.name]["checksum"] = new_checksum
            db.skills[item.name]["source_checksum"] = new_checksum
            db.skills[item.name]["updated_at"] = now
            if selected:
                meta = dict(db.skills[item.name].get("metadata") or {})
                meta["selected_skill"] = selected
                db.skills[item.name]["metadata"] = meta
            save_registry(paths.registry_path, db)
            updated.append(item.name)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    return updated
