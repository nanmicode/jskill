"""Load/save deploy manifest and collections JSON under ~/.ai/jskill/."""

from __future__ import annotations

import json
from pathlib import Path

from jskill.models import CollectionsDB, DeployManifest
from jskill.registry import utc_now_iso


def _atomic_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_deploy_manifest(path: Path) -> DeployManifest:
    if not path.is_file():
        return DeployManifest()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return DeployManifest()
    if not isinstance(data, dict):
        return DeployManifest()
    return DeployManifest.from_dict(data)


def save_deploy_manifest(path: Path, manifest: DeployManifest) -> None:
    manifest.updated_at = utc_now_iso()
    _atomic_write(path, manifest.to_dict())


def load_collections(path: Path) -> CollectionsDB:
    if not path.is_file():
        return CollectionsDB()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return CollectionsDB()
    if not isinstance(data, dict):
        return CollectionsDB()
    return CollectionsDB.from_dict(data)


def save_collections(path: Path, db: CollectionsDB) -> None:
    db.updated_at = utc_now_iso()
    _atomic_write(path, db.to_dict())
