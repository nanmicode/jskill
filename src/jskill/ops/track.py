"""Establish update-check baselines for installed skills (writes registry only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from jskill.config import Paths
from jskill.gitutil import git_ls_remote_head, parse_source
from jskill.registry import (
    compute_checksum,
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
    utc_now_iso,
)
from jskill.safety import SafetyError, confirm_destructive


@dataclass
class TrackResult:
    name: str
    outcome: str  # TRACKED | LOCAL_ONLY | SKIPPED | ERROR
    commit: Optional[str] = None
    repository: Optional[str] = None
    message: str = ""


def _ensure_registry_entry(paths: Paths, name: str) -> dict:
    db = load_registry(paths.registry_path)
    if name not in db.skills:
        records = scan_all(paths.skill_root)
        db = merge_scan_into_registry(db, records, paths.skill_root)
        save_registry(paths.registry_path, db)
        db = load_registry(paths.registry_path)
    if name not in db.skills:
        raise SafetyError(f"Skill not found: {name}")
    return db.skills[name]


def track_skill(
    paths: Paths,
    name: str,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> TrackResult:
    """Create a remote baseline for one skill (registry metadata only)."""
    skill_dir = paths.skill_root / name
    if not skill_dir.is_dir() or skill_dir.is_symlink():
        raise SafetyError(f"Skill directory not found: {skill_dir}")

    db = load_registry(paths.registry_path)
    if name not in db.skills:
        db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)

    entry = db.skills.get(name)
    if entry is None:
        raise SafetyError(f"Skill not found in registry or library: {name}")

    source = entry.get("source") or "local"
    parsed = parse_source(source)
    repository = entry.get("repository") or parsed.repository
    if not repository or parse_source(repository).source_type != "git":
        # Also try parsing source alone.
        if parsed.source_type != "git" or not parsed.repository:
            entry["tracked"] = False
            entry["updated_at"] = utc_now_iso()
            save_registry(paths.registry_path, db)
            return TrackResult(
                name=name,
                outcome="LOCAL_ONLY",
                message="No reliable git repository; marked local-only",
            )
        repository = parsed.repository

    planned = [
        f"query remote HEAD for {repository}",
        f"set tracked baseline commit for {name} in {paths.registry_path}",
        "skill files will not be modified",
    ]
    if not confirm_destructive(
        f"Track skill '{name}' (registry baseline only)?",
        planned,
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Track aborted by user")

    remote = git_ls_remote_head(repository)
    if not remote:
        return TrackResult(
            name=name,
            outcome="ERROR",
            repository=repository,
            message="SOURCE_UNAVAILABLE: could not query remote HEAD",
        )

    checksum = compute_checksum(skill_dir)
    now = utc_now_iso()
    entry["source"] = source if source != "local" else repository
    entry["repository"] = repository
    entry["source_type"] = "git"
    entry["commit"] = remote
    entry["tracked"] = True
    entry["checksum"] = checksum
    entry["source_checksum"] = checksum
    entry["updated_at"] = now
    if not entry.get("installed_at"):
        entry["installed_at"] = now
    # Keep selected_skill in source fragment if present.
    selected = (entry.get("metadata") or {}).get("selected_skill")
    if selected and "#" not in str(entry.get("source") or ""):
        entry["source"] = f"{repository}#{selected}"

    save_registry(paths.registry_path, db)
    return TrackResult(
        name=name,
        outcome="TRACKED",
        commit=remote,
        repository=repository,
        message=f"Baseline set to {remote[:12]}",
    )


def track_all(
    paths: Paths,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> List[TrackResult]:
    """Track every skill in the registry / library."""
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)
    names = sorted(db.skills.keys())
    if not names:
        return []

    if not confirm_destructive(
        f"Track {len(names)} skill(s) (registry baselines only)?",
        names[:30] + (["..."] if len(names) > 30 else []),
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Track --all aborted by user")

    results: List[TrackResult] = []
    for name in names:
        # Already confirmed once for --all.
        try:
            results.append(
                track_skill(paths, name, yes=True, interactive=False)
            )
        except SafetyError as exc:
            results.append(
                TrackResult(name=name, outcome="ERROR", message=str(exc))
            )
    return results
