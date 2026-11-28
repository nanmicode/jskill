"""Mutating ops tests — only inside tmp fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from jskill.ops.add import add_skill
from jskill.ops.deploy import apply_deploy, build_deploy_plan
from jskill.ops.enable_disable import disable_skill, enable_skill
from jskill.ops.remove import remove_skill
from jskill.registry import load_registry, scan_all
from jskill.safety import SafetyError


def _make_external_skill(tmp_path: Path, name: str = "gamma") -> Path:
    src = tmp_path / "external" / name
    src.mkdir(parents=True)
    (src / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: external\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    (src / "extra.md").write_text("extra\n", encoding="utf-8")
    (src / ".git").mkdir()
    (src / ".git" / "config").write_text("nope\n", encoding="utf-8")
    (src / "node_modules").mkdir()
    (src / "node_modules" / "x").write_text("x\n", encoding="utf-8")
    return src


def test_merge_skips_self_ref_symlink_from_registry(fake_home):
    """Self-referential top-level symlink must not become a registry skill."""
    from jskill.registry import merge_scan_into_registry, save_registry

    db = load_registry(fake_home.registry_path)
    # Simulate V0.1 bug: manually inject stale symlink entry.
    db.skills["skills"] = {
        "name": "skills",
        "path": str(fake_home.skill_root / "skills"),
        "source": "local",
        "status": "enabled",
        "installed_targets": [],
        "checksum": None,
        "metadata": {},
    }
    save_registry(fake_home.registry_path, db)
    assert "skills" in load_registry(fake_home.registry_path).skills

    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    save_registry(fake_home.registry_path, db)

    db = load_registry(fake_home.registry_path)
    assert "skills" not in db.skills
    assert all(
        (fake_home.skill_root / name / "SKILL.md").is_file() for name in db.skills
    )


def test_add_copies_without_git_or_node_modules(fake_home, tmp_path):
    src = _make_external_skill(tmp_path)
    name, dest = add_skill(fake_home, str(src), yes=True, interactive=False)
    assert name == "gamma"
    assert dest.is_dir()
    assert (dest / "SKILL.md").is_file()
    assert (dest / "extra.md").is_file()
    assert not (dest / ".git").exists()
    assert not (dest / "node_modules").exists()
    db = load_registry(fake_home.registry_path)
    assert "gamma" in db.skills
    assert db.skills["gamma"]["status"] == "enabled"


def test_add_refuses_overwrite(fake_home, tmp_path):
    src = _make_external_skill(tmp_path, name="alpha")
    with pytest.raises(SafetyError, match="overwrite"):
        add_skill(fake_home, str(src), yes=True, interactive=False)


def _make_multi_skill_repo(tmp_path: Path) -> Path:
    """Local multi-skill tree: design-mobile-apps + other-skill (+ broken)."""
    repo = tmp_path / "multi-skills-repo"
    for name, body in (
        ("design-mobile-apps", "mobile"),
        ("other-skill", "other"),
    ):
        d = repo / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {body}\n---\n\n# {name}\n",
            encoding="utf-8",
        )
        (d / "notes.txt").write_text(f"{body}\n", encoding="utf-8")
    # Directory that exists but is not a valid skill (no SKILL.md).
    broken = repo / "broken-skill"
    broken.mkdir()
    (broken / "README.md").write_text("no skill md\n", encoding="utf-8")
    return repo


def test_add_skill_from_local_multi_repo(fake_home, tmp_path):
    repo = _make_multi_skill_repo(tmp_path)
    before = {p.name for p in fake_home.skill_root.iterdir()}

    name, dest = add_skill(
        fake_home,
        str(repo),
        skill="design-mobile-apps",
        yes=True,
        interactive=False,
    )
    assert name == "design-mobile-apps"
    assert (dest / "SKILL.md").is_file()
    assert (dest / "notes.txt").read_text(encoding="utf-8") == "mobile\n"
    # Only the selected skill was added — not the whole repo / siblings.
    assert not (fake_home.skill_root / "other-skill").exists()
    assert not (fake_home.skill_root / "multi-skills-repo").exists()
    after = {p.name for p in fake_home.skill_root.iterdir()}
    assert after - before == {"design-mobile-apps"}

    db = load_registry(fake_home.registry_path)
    assert db.skills["design-mobile-apps"]["source"].endswith("#design-mobile-apps")
    assert db.skills["design-mobile-apps"]["metadata"]["selected_skill"] == "design-mobile-apps"


def test_add_skill_from_git_url(fake_home, tmp_path, monkeypatch):
    """Git URL + --skill: clone/git helpers mocked; never hits the network."""
    repo = _make_multi_skill_repo(tmp_path)

    def fake_clone(url: str, dest: Path) -> None:
        assert "github.com" in url
        # Simulate shallow clone contents (plain tree, not a real git repo).
        shutil_copy = __import__("shutil").copytree
        shutil_copy(repo, dest)

    monkeypatch.setattr("jskill.ops.add._clone_git", fake_clone)
    monkeypatch.setattr("jskill.ops.add.git_rev_parse", lambda *_a, **_k: "abc123")
    monkeypatch.setattr("jskill.ops.add.git_current_branch", lambda *_a, **_k: "main")
    monkeypatch.setattr(
        "jskill.ops.add.git_ls_remote_head",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no network")),
    )

    name, dest = add_skill(
        fake_home,
        "https://github.com/designed-by-ai/skills",
        skill="design-mobile-apps",
        yes=True,
        interactive=False,
    )
    assert name == "design-mobile-apps"
    assert (dest / "SKILL.md").is_file()
    assert not (fake_home.skill_root / "other-skill").exists()
    db = load_registry(fake_home.registry_path)
    assert (
        db.skills["design-mobile-apps"]["source"]
        == "https://github.com/designed-by-ai/skills#design-mobile-apps"
    )
    assert db.skills["design-mobile-apps"]["commit"] == "abc123"


def test_add_skill_not_found(fake_home, tmp_path):
    repo = _make_multi_skill_repo(tmp_path)
    before = sorted(p.name for p in fake_home.skill_root.iterdir())
    with pytest.raises(SafetyError, match="not found"):
        add_skill(
            fake_home,
            str(repo),
            skill="does-not-exist",
            yes=True,
            interactive=False,
        )
    after = sorted(p.name for p in fake_home.skill_root.iterdir())
    assert after == before


def test_add_skill_missing_skill_md(fake_home, tmp_path):
    repo = _make_multi_skill_repo(tmp_path)
    before = sorted(p.name for p in fake_home.skill_root.iterdir())
    with pytest.raises(SafetyError, match="no SKILL.md"):
        add_skill(
            fake_home,
            str(repo),
            skill="broken-skill",
            yes=True,
            interactive=False,
        )
    after = sorted(p.name for p in fake_home.skill_root.iterdir())
    assert after == before


def test_add_skill_refuses_overwrite_existing(fake_home, tmp_path):
    repo = _make_multi_skill_repo(tmp_path)
    # Plant a colliding destination name.
    existing = fake_home.skill_root / "design-mobile-apps"
    existing.mkdir()
    (existing / "SKILL.md").write_text(
        "---\nname: design-mobile-apps\ndescription: existing\n---\n",
        encoding="utf-8",
    )
    with pytest.raises(SafetyError, match="overwrite"):
        add_skill(
            fake_home,
            str(repo),
            skill="design-mobile-apps",
            yes=True,
            interactive=False,
        )
    # Existing content untouched.
    assert "existing" in (existing / "SKILL.md").read_text(encoding="utf-8")


def test_add_multi_repo_without_skill_flag_errors(fake_home, tmp_path):
    repo = _make_multi_skill_repo(tmp_path)
    with pytest.raises(SafetyError, match="--skill"):
        add_skill(fake_home, str(repo), yes=True, interactive=False)


def test_enable_disable(fake_home):
    # Seed registry via add path scan
    from jskill.registry import merge_scan_into_registry, save_registry

    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    save_registry(fake_home.registry_path, db)

    disable_skill(fake_home, "alpha")
    assert load_registry(fake_home.registry_path).skills["alpha"]["status"] == "disabled"
    enable_skill(fake_home, "alpha")
    assert load_registry(fake_home.registry_path).skills["alpha"]["status"] == "enabled"


def test_remove_requires_confirmation_and_deletes(fake_home):
    target = fake_home.skill_root / "beta"
    assert target.is_dir()
    with pytest.raises(SafetyError, match="aborted"):
        remove_skill(fake_home, "beta", yes=False, interactive=False)
    assert target.is_dir()

    remove_skill(fake_home, "beta", yes=True, interactive=False)
    assert not target.exists()
    assert "beta" not in load_registry(fake_home.registry_path).skills


def test_remove_refuses_self_ref_symlink(fake_home):
    with pytest.raises(SafetyError, match="self-referential"):
        remove_skill(fake_home, "skills", yes=True, interactive=False)
    assert (fake_home.skill_root / "skills").is_symlink()


def test_deploy_dry_run_blocks_symlink_targets(fake_home):
    from jskill.registry import merge_scan_into_registry, save_registry

    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    save_registry(fake_home.registry_path, db)

    plan = build_deploy_plan(fake_home, dry_run=True, targets=["claude", "agents"])
    assert plan.blocked_targets
    assert plan.copy_count == 0
    assert all(
        a.action == "BLOCKED" for a in plan.actions if a.agent in {"claude", "agents"}
    )


def test_deploy_apply_refuses_symlink_topology(fake_home):
    plan = build_deploy_plan(fake_home, dry_run=False, targets=["claude", "agents"])
    with pytest.raises(SafetyError, match="blocked"):
        apply_deploy(fake_home, plan, yes=True, interactive=False)


def test_deploy_apply_copies_into_real_dirs(real_dirs_home):
    paths = real_dirs_home
    from jskill.registry import merge_scan_into_registry, save_registry

    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)

    # Disable beta — should not be copied.
    disable_skill(paths, "beta")

    plan = build_deploy_plan(
        paths, dry_run=False, targets=["claude", "agents", "codex"]
    )
    assert plan.copy_count > 0
    assert not plan.blocked_targets
    apply_deploy(paths, plan, yes=True, interactive=False)

    assert (paths.claude_skills / "alpha" / "SKILL.md").is_file()
    assert (paths.agents_skills / "alpha" / "SKILL.md").is_file()
    assert (paths.codex_skills / "alpha" / "SKILL.md").is_file()
    assert not (paths.claude_skills / "beta").exists()

    # Source unchanged.
    assert (paths.skill_root / "alpha" / "SKILL.md").is_file()
    assert (paths.skill_root / "beta" / "SKILL.md").is_file()

    # Codex .system untouched.
    assert (paths.codex_skills / ".system").is_dir()
    marker = paths.codex_system / ".codex-system-skills.marker"
    assert marker.read_text(encoding="utf-8") == "x\n"
    assert not (paths.codex_system / "alpha").exists()

    db = load_registry(paths.registry_path)
    assert "claude" in db.skills["alpha"]["installed_targets"]
    assert "agents" in db.skills["alpha"]["installed_targets"]
    assert "codex" in db.skills["alpha"]["installed_targets"]


def test_deploy_protects_codex_system(real_dirs_home):
    plan = build_deploy_plan(real_dirs_home, dry_run=True, targets=["codex"])
    assert any(a.agent == "codex" for a in plan.actions)
    assert "codex" in real_dirs_home.deploy_targets
    # Ensure no action writes under .system
    for a in plan.actions:
        assert ".system" not in Path(a.dest).parts or a.action == "BLOCKED"
