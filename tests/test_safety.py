"""Safety guard tests — Codex .system and backups are untouchable."""

from __future__ import annotations

from pathlib import Path

import pytest

from jskill.safety import (
    SafetyError,
    assert_not_backup,
    assert_not_codex_system,
    assert_under_root,
    detect_self_referential_symlink,
    is_codex_system_path,
)


def test_codex_system_is_detected(fake_home):
    paths = fake_home
    assert is_codex_system_path(paths.codex_system, paths)
    assert is_codex_system_path(paths.codex_system / "skill-creator", paths)
    assert not is_codex_system_path(paths.skill_root / "alpha", paths)


def test_assert_not_codex_system_blocks(fake_home):
    with pytest.raises(SafetyError, match="Codex system"):
        assert_not_codex_system(fake_home.codex_system / "skill-creator" / "x", fake_home)


def test_assert_not_backup_blocks(fake_home):
    with pytest.raises(SafetyError, match="backup"):
        assert_not_backup(fake_home.backups[0] / "marker", fake_home)


def test_path_escape_blocked(fake_home, tmp_path):
    root = fake_home.skill_root
    outside = tmp_path / "outside" / "skill"
    outside.mkdir(parents=True)
    with pytest.raises(SafetyError, match="outside allowed root"):
        assert_under_root(outside, root)


def test_self_referential_symlink_detected(fake_home):
    link = fake_home.skill_root / "skills"
    assert link.is_symlink()
    assert detect_self_referential_symlink(link, fake_home.skill_root)


def test_codex_system_files_untouched_after_ops(fake_home):
    """Marker content must remain identical (no writes)."""
    marker = fake_home.codex_system / ".codex-system-skills.marker"
    before = marker.read_text(encoding="utf-8")
    # Attempted guarded asserts only.
    with pytest.raises(SafetyError):
        assert_not_codex_system(marker, fake_home, action="write")
    assert marker.read_text(encoding="utf-8") == before
