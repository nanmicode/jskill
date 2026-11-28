"""Scan skill root and persist ~/.ai/jskill/registry.json metadata."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from jskill.config import COPY_SKIP_NAMES
from jskill.gitutil import parse_source
from jskill.models import RegistryDB, SkillRecord, SkillStatus
from jskill.skillmd import parse_frontmatter, read_skill_md


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def iter_skill_entries(skill_root: Path) -> List[Path]:
    """List top-level entries under skill root (dirs + symlinks), sorted."""
    if not skill_root.exists():
        return []
    entries: List[Path] = []
    for child in skill_root.iterdir():
        if child.name in {".", ".."}:
            continue
        entries.append(child)
    return sorted(entries, key=lambda p: p.name.lower())


def is_skill_candidate(entry: Path) -> bool:
    """Top-level dirs (or symlinked dirs) that look like skills."""
    if entry.name.startswith(".") and entry.name != ".kits":
        return False
    if entry.is_symlink():
        return True
    return entry.is_dir()


def compute_checksum(skill_dir: Path) -> Optional[str]:
    """SHA256 over relative paths + file digests (skips heavy/noise dirs)."""
    if not skill_dir.is_dir() or skill_dir.is_symlink():
        return None
    h = hashlib.sha256()
    files: List[Path] = []
    for root, dirs, filenames in os.walk(skill_dir, followlinks=False):
        dirs[:] = [d for d in dirs if d not in COPY_SKIP_NAMES and not d.startswith(".git")]
        for fn in filenames:
            if fn.endswith((".pyc", ".pyo", ".tmp")):
                continue
            files.append(Path(root) / fn)
    for fp in sorted(files, key=lambda p: str(p.relative_to(skill_dir))):
        rel = str(fp.relative_to(skill_dir)).replace(os.sep, "/")
        h.update(rel.encode("utf-8"))
        try:
            h.update(fp.read_bytes())
        except OSError:
            continue
    return h.hexdigest()


def measure_tree(skill_dir: Path) -> Tuple[int, int, Optional[float]]:
    """Return (file_count, size_bytes, mtime) without following symlinks."""
    if skill_dir.is_symlink():
        try:
            return 0, 0, skill_dir.lstat().st_mtime
        except OSError:
            return 0, 0, None
    file_count = 0
    size = 0
    mtime: Optional[float] = None
    try:
        mtime = skill_dir.stat().st_mtime
    except OSError:
        pass
    for root, dirs, filenames in os.walk(skill_dir, followlinks=False):
        dirs[:] = [d for d in dirs if d not in COPY_SKIP_NAMES]
        for fn in filenames:
            fp = Path(root) / fn
            if fp.is_symlink():
                continue
            try:
                st = fp.stat()
            except OSError:
                continue
            file_count += 1
            size += st.st_size
            if mtime is None or st.st_mtime > mtime:
                mtime = st.st_mtime
    return file_count, size, mtime


def scan_skill(entry: Path, *, source_default: str = "local") -> SkillRecord:
    """Build a SkillRecord from a top-level skill entry (read-only)."""
    name = entry.name
    is_link = entry.is_symlink()
    link_target = os.readlink(entry) if is_link else None

    record = SkillRecord(
        name=name,
        path=str(entry),
        source=source_default,
        is_symlink=is_link,
        symlink_target=link_target,
        has_skill_md=False,
        status=SkillStatus.ENABLED.value,
    )

    if is_link:
        return record

    skill_md_path, text = read_skill_md(entry)
    record.has_skill_md = skill_md_path is not None and text is not None
    if text:
        fm = parse_frontmatter(text)
        record.frontmatter_name = fm.name
        record.description = fm.description
        record.version = fm.version
        record.category = fm.category
        if fm.parse_error:
            record.metadata["frontmatter_error"] = fm.parse_error
        if fm.missing:
            record.metadata["frontmatter_missing"] = True
        source_meta = fm.raw.get("metadata") if isinstance(fm.raw, dict) else None
        if isinstance(source_meta, dict) and source_meta.get("source"):
            record.source = str(source_meta["source"])
        elif fm.raw.get("source"):
            record.source = str(fm.raw["source"])

    parsed = parse_source(record.source)
    record.source_type = parsed.source_type
    record.repository = parsed.repository

    file_count, size_bytes, mtime = measure_tree(entry)
    record.file_count = file_count
    record.size_bytes = size_bytes
    record.mtime = mtime
    record.checksum = compute_checksum(entry)
    return record


def scan_all(skill_root: Path) -> List[SkillRecord]:
    """Scan every top-level candidate under the skill root."""
    records: List[SkillRecord] = []
    for entry in iter_skill_entries(skill_root):
        if not is_skill_candidate(entry):
            continue
        if entry.name == ".kits":
            continue
        records.append(scan_skill(entry))
    return records


def load_registry(path: Path) -> RegistryDB:
    """Load registry.json or return an empty DB."""
    if not path.is_file():
        return RegistryDB(version=2)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return RegistryDB(version=2)
    if not isinstance(data, dict):
        return RegistryDB(version=2)
    db = RegistryDB.from_dict(data)
    # Soft-upgrade schema version marker (fields remain backward compatible).
    if db.version < 2:
        db.version = 2
    return db


def save_registry(path: Path, db: RegistryDB) -> None:
    """Write registry.json atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db.updated_at = utc_now_iso()
    if db.version < 2:
        db.version = 2
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(db.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _preserve(prev: dict, key: str, rec_dict: dict) -> None:
    if prev.get(key) is not None and rec_dict.get(key) in (None, "", [], {}):
        rec_dict[key] = prev[key]


def merge_scan_into_registry(
    db: RegistryDB,
    records: Iterable[SkillRecord],
    skill_root: Path,
) -> RegistryDB:
    """Update registry entries from a fresh scan; preserve managed fields.

    Only real skills with SKILL.md are registered. Symlinks are audit-only.
    """
    db.skill_root = str(skill_root)
    db.version = 2
    existing = db.skills
    new_skills: Dict[str, Dict] = {}
    for rec in records:
        if rec.is_symlink or not rec.has_skill_md:
            continue
        prev = existing.get(rec.name, {})
        if prev.get("status") in {SkillStatus.ENABLED.value, SkillStatus.DISABLED.value}:
            rec.status = prev["status"]

        # Never let SKILL.md frontmatter wipe jskill-managed git provenance.
        managed_git = bool(
            prev.get("tracked")
            or prev.get("commit")
            or prev.get("source_type") == "git"
            or (prev.get("repository") and prev.get("source"))
        )
        if managed_git:
            for key in (
                "source",
                "repository",
                "source_type",
                "commit",
                "branch",
                "tracked",
                "source_checksum",
            ):
                if prev.get(key) is not None:
                    setattr(rec, key, prev[key])
        else:
            if prev.get("source") and prev.get("source") != "local":
                if not rec.source or rec.source == "local":
                    rec.source = prev["source"]
                    parsed = parse_source(rec.source)
                    rec.source_type = parsed.source_type
                    rec.repository = parsed.repository
            for key in ("repository", "source_type", "commit", "branch", "source_checksum"):
                if prev.get(key) is not None:
                    setattr(rec, key, prev[key])

        for key in ("installed_at", "updated_at", "installed_targets", "last_audit"):
            if prev.get(key) is not None:
                setattr(rec, key, prev[key])

        if "tracked" in prev:
            rec.tracked = bool(prev.get("tracked"))

        if prev.get("metadata"):
            merged_meta = dict(prev["metadata"])
            merged_meta.update(rec.metadata)
            rec.metadata = merged_meta

        # Seed source_checksum only for brand-new untracked rows.
        if not prev and not rec.source_checksum and rec.checksum:
            rec.source_checksum = rec.checksum

        entry = rec.to_registry_dict()
        # Keep explicit tracked flag even if False.
        if "tracked" in prev:
            entry["tracked"] = bool(prev.get("tracked"))
        new_skills[rec.name] = entry
    db.skills = new_skills
    return db


def get_status_map(db: RegistryDB) -> Dict[str, str]:
    return {
        name: (data.get("status") or SkillStatus.ENABLED.value)
        for name, data in db.skills.items()
    }


def set_skill_status(db: RegistryDB, name: str, status: SkillStatus) -> None:
    if name not in db.skills:
        raise KeyError(name)
    db.skills[name]["status"] = status.value
    db.skills[name]["enabled"] = status == SkillStatus.ENABLED


def enabled_skill_names(db: RegistryDB, fallback_names: Iterable[str]) -> List[str]:
    """Names that should be deployed (enabled or unknown→enabled)."""
    status = get_status_map(db)
    out = []
    for name in fallback_names:
        st = status.get(name, SkillStatus.ENABLED.value)
        if st != SkillStatus.DISABLED.value:
            out.append(name)
    return out


def upsert_skill_entry(db: RegistryDB, name: str, **fields: object) -> None:
    """Update selected registry fields for one skill."""
    entry = db.skills.setdefault(name, {"name": name})
    for k, v in fields.items():
        entry[k] = v
