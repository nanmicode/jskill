"""Create portable backups of the skill library + jskill metadata."""

from __future__ import annotations

import json
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from jskill.config import Paths
from jskill.copyutil import iter_copy_plan
from jskill.registry import load_registry, save_registry, utc_now_iso
from jskill.safety import SafetyError, confirm_destructive


def default_backup_name() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"jskill-backup-{stamp}.tar.gz"


def create_backup(
    paths: Paths,
    output: Optional[Path] = None,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> Path:
    """Write tar.gz containing skills/ + registry + manifest + collections."""
    # Backup reads the main library only — never Codex .system.

    out = output or (Path.cwd() / default_backup_name())
    out = out.expanduser()
    if out.exists():
        raise SafetyError(f"Backup file already exists: {out}")

    planned = [
        f"write archive {out}",
        f"include skill root {paths.skill_root}",
        f"include {paths.registry_path}",
        f"include {paths.deploy_manifest_path}",
        f"include {paths.collections_path}",
    ]
    if not confirm_destructive(
        "Create jskill backup archive?",
        planned,
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Backup aborted by user")

    out.parent.mkdir(parents=True, exist_ok=True)
    from jskill import __version__ as jskill_version

    meta = {
        "created_at": utc_now_iso(),
        "skill_root": str(paths.skill_root),
        "jskill_version": jskill_version,
    }

    with tarfile.open(out, "w:gz") as tar:
        # Metadata files (may be missing).
        meta_bytes = json.dumps(meta, indent=2).encode("utf-8")
        info = tarfile.TarInfo(name="backup_meta.json")
        info.size = len(meta_bytes)
        import io

        tar.addfile(info, io.BytesIO(meta_bytes))

        for label, path in (
            ("registry.json", paths.registry_path),
            ("deploy_manifest.json", paths.deploy_manifest_path),
            ("collections.json", paths.collections_path),
        ):
            if path.is_file():
                tar.add(path, arcname=label)

        # Skills (skip .git / node_modules via copy plan relative listing).
        skill_root = paths.skill_root
        if skill_root.is_dir():
            for child in sorted(skill_root.iterdir(), key=lambda p: p.name.lower()):
                if child.name.startswith(".") and child.name != ".kits":
                    continue
                if child.is_symlink():
                    continue
                if not child.is_dir():
                    continue
                for src_file, _dest in iter_copy_plan(child, Path(child.name)):
                    arc = f"skills/{child.name}/{src_file.relative_to(child).as_posix()}"
                    tar.add(src_file, arcname=arc)

    # Record last backup path in registry metadata.
    db = load_registry(paths.registry_path)
    db.last_backup = str(out.resolve())
    save_registry(paths.registry_path, db)
    return out.resolve()
