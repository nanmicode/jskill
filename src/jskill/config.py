"""Runtime paths and agent target configuration.

Default physical skill library is ~/.cursor/skills (no automatic layout migration).
Metadata lives under ~/.ai/jskill/ (registry, deploy manifest, collections).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


COPY_SKIP_NAMES = frozenset(
    {
        ".git",
        "node_modules",
        ".kits",
        "__pycache__",
        ".DS_Store",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "skills.backup",
        ".hvigor",
    }
)

COPY_SKIP_SUFFIXES = frozenset({".pyc", ".pyo", ".tmp", ".swp", ".bak"})

# Agent ids used by deploy / status / manifest.
AGENT_IDS = ("cursor", "claude", "agents", "codex")


@dataclass
class Paths:
    """Resolved filesystem locations for one jskill session."""

    home: Path
    skill_root: Path
    ai_skills: Path
    claude_skills: Path
    agents_skills: Path
    codex_skills: Path
    codex_system: Path
    jskill_dir: Path
    registry_path: Path
    deploy_manifest_path: Path
    collections_path: Path
    backups: List[Path] = field(default_factory=list)

    @property
    def deploy_targets(self) -> Dict[str, Path]:
        """Copy-deploy destinations (Cursor is also the main library)."""
        return {
            "cursor": self.skill_root,
            "claude": self.claude_skills,
            "agents": self.agents_skills,
            "codex": self.codex_skills,
        }


def expand(path: str | Path, home: Optional[Path] = None) -> Path:
    """Expand ~ and env vars; return absolute Path."""
    base = home or Path.home()
    text = os.path.expandvars(str(path))
    if text.startswith("~"):
        text = str(base / text[2:].lstrip("/")) if text != "~" else str(base)
    return Path(text).expanduser().resolve(strict=False)


def default_paths(home: Optional[Path] = None) -> Paths:
    """Build default Paths for the current (or test) home."""
    h = (home or Path.home()).resolve()
    jskill_dir = h / ".ai" / "jskill"
    return Paths(
        home=h,
        skill_root=h / ".cursor" / "skills",
        ai_skills=h / ".ai" / "skills",
        claude_skills=h / ".claude" / "skills",
        agents_skills=h / ".agents" / "skills",
        codex_skills=h / ".codex" / "skills",
        codex_system=h / ".codex" / "skills" / ".system",
        jskill_dir=jskill_dir,
        registry_path=jskill_dir / "registry.json",
        deploy_manifest_path=jskill_dir / "deploy_manifest.json",
        collections_path=jskill_dir / "collections.json",
        backups=[
            h / ".ai" / "skills.backup",
            h / ".agents" / "skills.backup",
            h / ".claude" / "skills.backup",
        ],
    )


def load_optional_overrides(paths: Paths) -> Paths:
    """Apply optional ~/.ai/jskill/config.json overrides (paths only)."""
    cfg_file = paths.jskill_dir / "config.json"
    if not cfg_file.is_file():
        return paths
    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return paths
    skill_root = data.get("skill_root")
    registry_path = data.get("registry_path")
    if skill_root:
        paths.skill_root = expand(skill_root, paths.home)
    if registry_path:
        paths.registry_path = expand(registry_path, paths.home)
        paths.jskill_dir = paths.registry_path.parent
        paths.deploy_manifest_path = paths.jskill_dir / "deploy_manifest.json"
        paths.collections_path = paths.jskill_dir / "collections.json"
    return paths
