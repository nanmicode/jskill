"""Personal skill collections (name lists + metadata, no content copies)."""

from __future__ import annotations

from typing import Dict, List, Optional

from jskill.config import Paths
from jskill.ops.deploy import apply_deploy, build_deploy_plan
from jskill.registry import load_registry, utc_now_iso
from jskill.safety import SafetyError, confirm_destructive
from jskill.store import load_collections, save_collections


def list_collections(paths: Paths) -> Dict[str, dict]:
    return load_collections(paths.collections_path).collections


def create_collection(
    paths: Paths,
    name: str,
    *,
    description: str = "",
) -> dict:
    name = name.strip()
    if not name or "/" in name or name.startswith("."):
        raise SafetyError(f"Invalid collection name: {name!r}")
    db = load_collections(paths.collections_path)
    if name in db.collections:
        raise SafetyError(f"Collection already exists: {name}")
    entry = {
        "name": name,
        "description": description,
        "skills": [],
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
    }
    db.collections[name] = entry
    save_collections(paths.collections_path, db)
    return entry


def add_to_collection(paths: Paths, collection: str, skill: str) -> dict:
    db = load_collections(paths.collections_path)
    if collection not in db.collections:
        raise SafetyError(f"Collection not found: {collection}")
    reg = load_registry(paths.registry_path)
    if skill not in reg.skills and not (paths.skill_root / skill / "SKILL.md").is_file():
        raise SafetyError(f"Skill not found in library/registry: {skill}")
    entry = db.collections[collection]
    skills = list(entry.get("skills") or [])
    if skill not in skills:
        skills.append(skill)
    entry["skills"] = skills
    entry["updated_at"] = utc_now_iso()
    save_collections(paths.collections_path, db)
    return entry


def remove_from_collection(paths: Paths, collection: str, skill: str) -> dict:
    db = load_collections(paths.collections_path)
    if collection not in db.collections:
        raise SafetyError(f"Collection not found: {collection}")
    entry = db.collections[collection]
    skills = [s for s in (entry.get("skills") or []) if s != skill]
    entry["skills"] = skills
    entry["updated_at"] = utc_now_iso()
    save_collections(paths.collections_path, db)
    return entry


def collection_info(paths: Paths, name: str) -> dict:
    db = load_collections(paths.collections_path)
    if name not in db.collections:
        raise SafetyError(f"Collection not found: {name}")
    return dict(db.collections[name])


def install_collection(
    paths: Paths,
    name: str,
    *,
    targets: Optional[List[str]] = None,
    dry_run: bool = True,
    yes: bool = False,
    interactive: bool = True,
) -> dict:
    """Deploy all skills in a collection to target agents (copy-deploy)."""
    info = collection_info(paths, name)
    skills = list(info.get("skills") or [])
    if not skills:
        raise SafetyError(f"Collection '{name}' has no skills")

    if not confirm_destructive(
        f"Install collection '{name}' ({len(skills)} skills)?",
        [f"skills: {', '.join(skills)}", f"targets: {targets or 'all usable'}"],
        yes=yes or dry_run,
        interactive=interactive and not dry_run,
    ):
        raise SafetyError("Collection install aborted")

    plan = build_deploy_plan(
        paths,
        dry_run=dry_run,
        only=skills,
        targets=targets,
    )
    result = {
        "collection": name,
        "skills": skills,
        "dry_run": dry_run,
        "actions": [
            {
                "agent": a.agent,
                "skill": a.skill,
                "action": a.action,
                "dest": a.dest,
                "reason": a.reason,
            }
            for a in plan.actions
        ],
        "blocked_targets": plan.blocked_targets,
    }
    if dry_run:
        return result
    apply_deploy(paths, plan, yes=True, interactive=False)
    return result
