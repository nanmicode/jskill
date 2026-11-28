"""backup / restore / path-traversal tests (tmp only)."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

import pytest

from jskill.ops.backup import create_backup
from jskill.ops.restore import apply_restore, build_restore_plan
from jskill.registry import load_registry, merge_scan_into_registry, save_registry, scan_all
from jskill.safety import SafetyError


def test_backup_and_restore_roundtrip(real_dirs_home, tmp_path):
    paths = real_dirs_home
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)

    out = tmp_path / "bk.tar.gz"
    create_backup(paths, out, yes=True, interactive=False)
    assert out.is_file()

    # Wipe a skill then restore.
    skill = paths.skill_root / "alpha"
    skill_md = (skill / "SKILL.md").read_text(encoding="utf-8")
    import shutil

    shutil.rmtree(skill)
    assert not skill.exists()

    plan = build_restore_plan(paths, out, dry_run=True)
    assert "alpha" in plan.new_skills
    assert plan.skill_count >= 2

    plan2 = build_restore_plan(paths, out, dry_run=False)
    apply_restore(paths, out, plan2, yes=True, interactive=False)
    assert skill.is_dir()
    assert "alpha" in (skill / "SKILL.md").read_text(encoding="utf-8")
    # Original content restored.
    assert (skill / "SKILL.md").read_text(encoding="utf-8") == skill_md


def test_restore_rejects_path_traversal(tmp_path, real_dirs_home):
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        data = b"pwned\n"
        info = tarfile.TarInfo(name="../escape/SKILL.md")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    with pytest.raises(SafetyError, match="traversal|Unsafe"):
        build_restore_plan(real_dirs_home, evil, dry_run=True)


def test_restore_rejects_system_path(tmp_path, real_dirs_home):
    evil = tmp_path / "system.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        data = b"nope\n"
        info = tarfile.TarInfo(name="skills/.system/evil/SKILL.md")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    with pytest.raises(SafetyError, match="\\.system"):
        build_restore_plan(real_dirs_home, evil, dry_run=True)
