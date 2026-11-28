"""Pytest fixtures: isolated fake $HOME skill topology (never touches real skills)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from jskill.config import Paths, default_paths


def _write_skill(root: Path, name: str, frontmatter_name: str | None = None, body: str = "Body") -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    fm_name = frontmatter_name if frontmatter_name is not None else name
    text = (
        "---\n"
        f"name: {fm_name}\n"
        f"description: Test skill {name}\n"
        "metadata:\n"
        "  version: 1.0.0\n"
        "---\n\n"
        f"# {name}\n\n{body}\n"
    )
    (d / "SKILL.md").write_text(text, encoding="utf-8")
    (d / "resource.txt").write_text("resource\n", encoding="utf-8")
    return d


@pytest.fixture()
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """Build a miniature topology mirroring V0.1 production layout."""
    home = tmp_path / "home"
    cursor_skills = home / ".cursor" / "skills"
    cursor_skills.mkdir(parents=True)

    # Main library skills.
    _write_skill(cursor_skills, "alpha")
    _write_skill(cursor_skills, "beta")
    # Name mismatch fixture.
    _write_skill(cursor_skills, "stitch-demo", frontmatter_name="stitch::demo")
    # Missing frontmatter.
    bad = cursor_skills / "no-fm"
    bad.mkdir()
    (bad / "SKILL.md").write_text("# no-fm\n\nNo frontmatter.\n", encoding="utf-8")
    # Script + .git noise.
    noisy = _write_skill(cursor_skills, "noisy")
    (noisy / "run.sh").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    (noisy / "run.sh").chmod(0o755)
    (noisy / ".git").mkdir()
    (noisy / ".git" / "config").write_text("x\n", encoding="utf-8")

    # Self-referential symlink (CRITICAL baseline issue).
    (cursor_skills / "skills").symlink_to(cursor_skills)

    # .kits (not a skill).
    (cursor_skills / ".kits" / "x").mkdir(parents=True)

    # Alias symlinks like production.
    (home / ".ai").mkdir()
    (home / ".ai" / "skills").symlink_to(cursor_skills)
    (home / ".claude").mkdir()
    (home / ".claude" / "skills").symlink_to(home / ".ai" / "skills")
    (home / ".agents").mkdir()
    (home / ".agents" / "skills").symlink_to(home / ".ai" / "skills")

    # Backups (must never be written).
    (home / ".ai" / "skills.backup").mkdir()
    (home / ".ai" / "skills.backup" / "marker").write_text("keep\n", encoding="utf-8")
    (home / ".agents" / "skills.backup").mkdir()
    (home / ".claude" / "skills.backup").mkdir()

    # Codex .system (forbidden write zone) + empty user area.
    system = home / ".codex" / "skills" / ".system"
    system.mkdir(parents=True)
    (system / ".codex-system-skills.marker").write_text("marker\n", encoding="utf-8")
    for n in ("skill-creator", "skill-installer"):
        d = system / n
        d.mkdir()
        (d / "SKILL.md").write_text(
            f"---\nname: {n}\ndescription: system\n---\n\n# {n}\n",
            encoding="utf-8",
        )

    monkeypatch.setenv("HOME", str(home))
    # Also nudge Path.home() via expanduser for libraries that use it.
    monkeypatch.setenv("USERPROFILE", str(home))  # harmless on macOS

    paths = default_paths(home=home)
    return paths


@pytest.fixture()
def real_dirs_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """Topology where Claude/Agents are real directories (copy-deployable)."""
    home = tmp_path / "home2"
    cursor_skills = home / ".cursor" / "skills"
    cursor_skills.mkdir(parents=True)
    _write_skill(cursor_skills, "alpha")
    _write_skill(cursor_skills, "beta")

    (home / ".ai").mkdir()
    # Keep ai as symlink to cursor (allowed), but claude/agents as REAL dirs.
    (home / ".ai" / "skills").symlink_to(cursor_skills)
    (home / ".claude" / "skills").mkdir(parents=True)
    (home / ".agents" / "skills").mkdir(parents=True)

    (home / ".ai" / "skills.backup").mkdir()
    (home / ".agents" / "skills.backup").mkdir()
    (home / ".claude" / "skills.backup").mkdir()

    # Codex user skills dir is a real directory; .system remains protected.
    codex_skills = home / ".codex" / "skills"
    codex_skills.mkdir(parents=True, exist_ok=True)
    system = codex_skills / ".system"
    system.mkdir(parents=True, exist_ok=True)
    (system / "skill-creator").mkdir()
    (system / ".codex-system-skills.marker").write_text("x\n", encoding="utf-8")

    monkeypatch.setenv("HOME", str(home))
    return default_paths(home=home)
