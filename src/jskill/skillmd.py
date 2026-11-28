"""SKILL.md frontmatter parsing (read-only; never rewrites files)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

from jskill.models import SkillFrontmatter

# Standard YAML frontmatter fence at file start.
_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


def read_skill_md(skill_dir: Path) -> Tuple[Optional[Path], Optional[str]]:
    """Locate SKILL.md (prefer exact case) and return (path, text)."""
    primary = skill_dir / "SKILL.md"
    if primary.is_file() and not primary.is_symlink():
        return primary, primary.read_text(encoding="utf-8", errors="replace")
    if primary.is_file():
        # Symlink to a file is still readable content for audit.
        try:
            return primary, primary.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return primary, None
    alt = skill_dir / "skill.md"
    if alt.is_file():
        return alt, alt.read_text(encoding="utf-8", errors="replace")
    return None, None


def parse_frontmatter(text: str) -> SkillFrontmatter:
    """Parse YAML frontmatter; report errors without mutating content."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return SkillFrontmatter(missing=True, parse_error="no YAML frontmatter")

    raw_yaml = match.group(1)
    try:
        data = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return SkillFrontmatter(parse_error=f"invalid YAML: {exc}")

    if data is None:
        data = {}
    if not isinstance(data, dict):
        return SkillFrontmatter(parse_error="frontmatter is not a mapping")

    version = _pick_version(data)
    category = data.get("category")
    if category is not None:
        category = str(category)

    name = data.get("name")
    desc = data.get("description")
    return SkillFrontmatter(
        name=str(name) if name is not None else None,
        description=str(desc) if desc is not None else None,
        version=version,
        category=category,
        raw=dict(data),
    )


def _pick_version(data: Dict[str, Any]) -> Optional[str]:
    """Accept version from top-level or metadata.version."""
    if "version" in data and data["version"] is not None:
        return str(data["version"])
    meta = data.get("metadata")
    if isinstance(meta, dict) and meta.get("version") is not None:
        return str(meta["version"])
    return None
