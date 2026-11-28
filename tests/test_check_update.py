"""check / update / track tests (tmp fixtures only; git mocked)."""

from __future__ import annotations

import pytest

from jskill.models import CheckState
from jskill.ops.add import add_skill
from jskill.ops.check import check_skill
from jskill.ops.track import track_all, track_skill
from jskill.ops.update import apply_update, build_update_plan
from jskill.registry import (
    compute_checksum,
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
)
from jskill.safety import SafetyError


def _seed_tracked(paths, name: str = "alpha", commit: str = "aaa111") -> None:
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    entry = db.skills[name]
    cs = compute_checksum(paths.skill_root / name)
    entry.update(
        {
            "source": f"https://github.com/example/skills#{name}",
            "repository": "https://github.com/example/skills",
            "source_type": "git",
            "commit": commit,
            "tracked": True,
            "checksum": cs,
            "source_checksum": cs,
            "metadata": {"selected_skill": name},
        }
    )
    save_registry(paths.registry_path, db)


def test_check_up_to_date(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="abc123")
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "abc123"
    )
    result = check_skill(fake_home, "alpha")
    assert result.state == CheckState.UP_TO_DATE.value
    assert result.tracked is True


def test_check_update_available(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="abc123")
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "fff999"
    )
    result = check_skill(fake_home, "alpha")
    assert result.state == CheckState.UPDATE_AVAILABLE.value
    assert result.remote_commit == "fff999"


def test_check_local_changed(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="abc123")
    db = load_registry(fake_home.registry_path)
    db.skills["alpha"]["source_checksum"] = "deadbeef" * 8
    save_registry(fake_home.registry_path, db)
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "abc123"
    )
    result = check_skill(fake_home, "alpha")
    assert result.state == CheckState.LOCAL_CHANGED.value


def test_check_source_unavailable(fake_home, monkeypatch):
    _seed_tracked(fake_home)
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: None
    )
    result = check_skill(fake_home, "alpha")
    assert result.state == CheckState.SOURCE_UNAVAILABLE.value


def test_check_local_only(fake_home):
    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    save_registry(fake_home.registry_path, db)
    result = check_skill(fake_home, "alpha")
    assert result.state == CheckState.LOCAL_ONLY.value


def test_check_untracked(fake_home):
    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    entry = db.skills["alpha"]
    entry.update(
        {
            "source": "https://github.com/example/skills#alpha",
            "repository": "https://github.com/example/skills",
            "source_type": "git",
            "commit": None,
            "tracked": False,
        }
    )
    save_registry(fake_home.registry_path, db)
    result = check_skill(fake_home, "alpha")
    assert result.state == CheckState.UNTRACKED.value
    assert "track" in result.message


def test_check_is_readonly(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="abc123")
    before = fake_home.registry_path.read_text(encoding="utf-8")
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "abc123"
    )
    check_skill(fake_home, "alpha")
    assert fake_home.registry_path.read_text(encoding="utf-8") == before


def test_track_single_skill(fake_home, monkeypatch):
    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    db.skills["alpha"].update(
        {
            "source": "https://github.com/example/skills#alpha",
            "repository": "https://github.com/example/skills",
            "source_type": "git",
            "commit": None,
            "tracked": False,
        }
    )
    save_registry(fake_home.registry_path, db)
    monkeypatch.setattr(
        "jskill.ops.track.git_ls_remote_head", lambda *_a, **_k: "trackcommit"
    )
    result = track_skill(fake_home, "alpha", yes=True, interactive=False)
    assert result.outcome == "TRACKED"
    assert result.commit == "trackcommit"
    entry = load_registry(fake_home.registry_path).skills["alpha"]
    assert entry["tracked"] is True
    assert entry["commit"] == "trackcommit"
    assert check_skill(fake_home, "alpha").state in {
        CheckState.UP_TO_DATE.value,
        CheckState.UPDATE_AVAILABLE.value,
        CheckState.SOURCE_UNAVAILABLE.value,
    }


def test_track_all_local_only(fake_home, monkeypatch):
    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    save_registry(fake_home.registry_path, db)
    monkeypatch.setattr(
        "jskill.ops.track.git_ls_remote_head", lambda *_a, **_k: "x"
    )
    results = track_all(fake_home, yes=True, interactive=False)
    assert results
    assert any(r.outcome == "LOCAL_ONLY" for r in results)


def test_add_git_records_commit(fake_home, tmp_path, monkeypatch):
    repo = tmp_path / "multi"
    skill = repo / "design-mobile-apps"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: design-mobile-apps\ndescription: x\n---\n\n# x\n",
        encoding="utf-8",
    )

    def fake_clone(url, dest):
        import shutil

        shutil.copytree(repo, dest)

    monkeypatch.setattr("jskill.ops.add._clone_git", fake_clone)
    monkeypatch.setattr("jskill.ops.add.git_rev_parse", lambda *_a, **_k: "addcommit")
    monkeypatch.setattr("jskill.ops.add.git_current_branch", lambda *_a, **_k: "main")

    name, dest = add_skill(
        fake_home,
        "https://github.com/designed-by-ai/skills",
        skill="design-mobile-apps",
        yes=True,
        interactive=False,
    )
    assert name == "design-mobile-apps"
    entry = load_registry(fake_home.registry_path).skills[name]
    assert entry["commit"] == "addcommit"
    assert entry["tracked"] is True
    assert entry["repository"] == "https://github.com/designed-by-ai/skills"
    assert entry["source_checksum"]


def test_update_requires_tracked(fake_home, monkeypatch):
    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    db.skills["alpha"].update(
        {
            "source": "https://github.com/example/skills#alpha",
            "repository": "https://github.com/example/skills",
            "source_type": "git",
            "commit": None,
            "tracked": False,
        }
    )
    save_registry(fake_home.registry_path, db)
    plan = build_update_plan(fake_home, ["alpha"], dry_run=True)
    assert plan.items[0].action == "blocked"
    assert "track" in plan.items[0].reason.lower()


def test_update_success(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="oldcommit")
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "newcommit"
    )

    def fake_fetch(repository, selected_skill, dest_name, work):
        skill_dir = work / "fetched"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\nname: alpha\ndescription: updated\n---\n\n# alpha\nupdated\n",
            encoding="utf-8",
        )
        return skill_dir, "newcommit", "main"

    monkeypatch.setattr("jskill.ops.update._fetch_remote_skill", fake_fetch)
    plan = build_update_plan(fake_home, ["alpha"], dry_run=False, force=False)
    assert plan.items[0].action == "update"
    updated = apply_update(fake_home, plan, yes=True, interactive=False)
    assert updated == ["alpha"]
    assert load_registry(fake_home.registry_path).skills["alpha"]["tracked"] is True


def test_update_failure_keeps_old(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="oldcommit")
    before = (fake_home.skill_root / "alpha" / "SKILL.md").read_text(encoding="utf-8")
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "newcommit"
    )

    def boom(*_a, **_k):
        raise RuntimeError("network down")

    monkeypatch.setattr("jskill.ops.update._fetch_remote_skill", boom)
    plan = build_update_plan(fake_home, ["alpha"], dry_run=False)
    with pytest.raises(SafetyError, match="fetch failed|current version kept"):
        apply_update(fake_home, plan, yes=True, interactive=False)
    assert (fake_home.skill_root / "alpha" / "SKILL.md").read_text(
        encoding="utf-8"
    ) == before


def test_update_blocks_local_changed_without_force(fake_home, monkeypatch):
    _seed_tracked(fake_home, commit="abc")
    db = load_registry(fake_home.registry_path)
    db.skills["alpha"]["source_checksum"] = "x" * 64
    save_registry(fake_home.registry_path, db)
    monkeypatch.setattr(
        "jskill.ops.check.git_ls_remote_head", lambda *_a, **_k: "zzz"
    )
    plan = build_update_plan(fake_home, ["alpha"], dry_run=True, force=False)
    assert plan.items[0].action == "blocked"
