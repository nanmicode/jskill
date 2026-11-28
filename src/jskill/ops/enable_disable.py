"""Enable / disable skills in the registry (does not delete files)."""

from __future__ import annotations

from jskill.config import Paths
from jskill.models import SkillStatus
from jskill.registry import (
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
    set_skill_status,
)
from jskill.safety import SafetyError


def _ensure_registered(paths: Paths, name: str) -> None:
    db = load_registry(paths.registry_path)
    if name not in db.skills:
        # Refresh from disk once.
        records = scan_all(paths.skill_root)
        db = merge_scan_into_registry(db, records, paths.skill_root)
        save_registry(paths.registry_path, db)
    db = load_registry(paths.registry_path)
    if name not in db.skills:
        raise SafetyError(f"Skill not found in registry or skill root: {name}")


def enable_skill(paths: Paths, name: str) -> str:
    _ensure_registered(paths, name)
    db = load_registry(paths.registry_path)
    set_skill_status(db, name, SkillStatus.ENABLED)
    save_registry(paths.registry_path, db)
    return name


def disable_skill(paths: Paths, name: str) -> str:
    _ensure_registered(paths, name)
    db = load_registry(paths.registry_path)
    set_skill_status(db, name, SkillStatus.DISABLED)
    save_registry(paths.registry_path, db)
    return name
