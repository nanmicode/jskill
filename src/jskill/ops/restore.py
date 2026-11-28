"""Restore skill library + metadata from a jskill backup archive."""

from __future__ import annotations

import io
import json
import shutil
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

from jskill.config import Paths
from jskill.copyutil import copy_skill_tree, remove_tree
from jskill.registry import compute_checksum, load_registry, save_registry, utc_now_iso
from jskill.models import CollectionsDB, DeployManifest
from jskill.safety import (
    SafetyError,
    assert_not_codex_system,
    assert_under_root,
    confirm_destructive,
)
from jskill.store import save_collections, save_deploy_manifest


FORBIDDEN_PREFIXES = (
    "/etc",
    "/usr",
    "/bin",
    "/sbin",
    "/System",
    "/private/etc",
)


@dataclass
class RestorePlan:
    dry_run: bool
    archive: str
    new_skills: List[str] = field(default_factory=list)
    changed_skills: List[str] = field(default_factory=list)
    unchanged_skills: List[str] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    skill_count: int = 0
    errors: List[str] = field(default_factory=list)


def _safe_members(tar: tarfile.TarFile) -> List[tarfile.TarInfo]:
    """Reject path traversal and absolute paths."""
    safe: List[tarfile.TarInfo] = []
    for member in tar.getmembers():
        name = member.name.replace("\\", "/")
        if name.startswith("/") or name.startswith("~"):
            raise SafetyError(f"Unsafe absolute path in archive: {member.name}")
        parts = Path(name).parts
        if ".." in parts:
            raise SafetyError(f"Path traversal in archive: {member.name}")
        if name.startswith("skills/.system") or "/.system/" in f"/{name}/":
            raise SafetyError(f"Archive attempts to write Codex .system path: {member.name}")
        safe.append(member)
    return safe


def _extract_to_tmp(archive: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="jskill-restore-"))
    with tarfile.open(archive, "r:gz") as tar:
        members = _safe_members(tar)
        tar.extractall(tmp, members=members)
    return tmp


def build_restore_plan(paths: Paths, archive: Path, *, dry_run: bool = True) -> RestorePlan:
    """Compare archive skills against current library (read-only extract to tmp)."""
    archive = archive.expanduser()
    if not archive.is_file():
        raise SafetyError(f"Backup archive not found: {archive}")

    plan = RestorePlan(dry_run=dry_run, archive=str(archive))
    tmp = _extract_to_tmp(archive)
    try:
        skills_dir = tmp / "skills"
        if not skills_dir.is_dir():
            plan.errors.append("archive missing skills/ directory")
            return plan

        names = sorted(
            p.name
            for p in skills_dir.iterdir()
            if p.is_dir() and not p.is_symlink()
        )
        plan.skill_count = len(names)
        for name in names:
            src = skills_dir / name
            dest = paths.skill_root / name
            src_cs = compute_checksum(src)
            if not dest.exists():
                plan.new_skills.append(name)
            else:
                dest_cs = compute_checksum(dest)
                if dest_cs == src_cs:
                    plan.unchanged_skills.append(name)
                else:
                    # Treat checksum mismatch as conflict (needs confirm to overwrite).
                    plan.conflicts.append(name)
                    plan.changed_skills.append(name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return plan


def apply_restore(
    paths: Paths,
    archive: Path,
    plan: RestorePlan,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> RestorePlan:
    """Restore skills + metadata. Never writes Codex .system."""
    if plan.dry_run:
        raise SafetyError("Refusing apply on dry-run restore plan")

    lines = [
        f"restore {plan.skill_count} skills from {archive}",
        f"new={len(plan.new_skills)} changed={len(plan.changed_skills)} "
        f"unchanged={len(plan.unchanged_skills)} conflicts={len(plan.conflicts)}",
    ]
    if plan.conflicts:
        lines.append("Conflicts (will overwrite): " + ", ".join(plan.conflicts[:20]))

    if not confirm_destructive(
        "Restore jskill backup into main library?",
        lines,
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Restore aborted by user")

    # Guard destinations (skill_root only — never Codex .system).
    assert_under_root(paths.skill_root, paths.skill_root, action="restore")

    for prefix in FORBIDDEN_PREFIXES:
        if str(paths.skill_root).startswith(prefix):
            raise SafetyError(f"Refusing restore into forbidden root: {paths.skill_root}")

    tmp = _extract_to_tmp(Path(archive))
    try:
        skills_dir = tmp / "skills"
        paths.skill_root.mkdir(parents=True, exist_ok=True)
        for child in skills_dir.iterdir():
            if not child.is_dir() or child.is_symlink():
                continue
            dest = paths.skill_root / child.name
            assert_under_root(dest, paths.skill_root, action="restore write")
            assert_not_codex_system(dest, paths, action="restore write")
            if dest.exists():
                remove_tree(dest)
            copy_skill_tree(child, dest)

        # Restore metadata files if present.
        reg_src = tmp / "registry.json"
        if reg_src.is_file():
            data = json.loads(reg_src.read_text(encoding="utf-8"))
            # Rewrite skill paths to current skill_root.
            skills = data.get("skills") or {}
            for name, entry in skills.items():
                if isinstance(entry, dict):
                    entry["path"] = str(paths.skill_root / name)
            data["skill_root"] = str(paths.skill_root)
            paths.registry_path.parent.mkdir(parents=True, exist_ok=True)
            paths.registry_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

        man_src = tmp / "deploy_manifest.json"
        if man_src.is_file():
            man = DeployManifest.from_dict(json.loads(man_src.read_text(encoding="utf-8")))
            save_deploy_manifest(paths.deploy_manifest_path, man)

        col_src = tmp / "collections.json"
        if col_src.is_file():
            col = CollectionsDB.from_dict(json.loads(col_src.read_text(encoding="utf-8")))
            save_collections(paths.collections_path, col)

        db = load_registry(paths.registry_path)
        db.last_backup = str(Path(archive).resolve())
        save_registry(paths.registry_path, db)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return plan
