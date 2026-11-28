"""V1 deploy: cursor source, conflict detection, codex .system protection."""

from __future__ import annotations

from jskill.ops.deploy import apply_deploy, build_deploy_plan
from jskill.registry import (
    compute_checksum,
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
)
from jskill.store import load_deploy_manifest


def test_deploy_cursor_is_source(real_dirs_home):
    paths = real_dirs_home
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)
    plan = build_deploy_plan(paths, dry_run=True, targets=["cursor"])
    assert all(a.action == "SOURCE" for a in plan.actions)
    assert plan.copy_count == 0


def test_deploy_conflict_when_target_locally_edited(real_dirs_home):
    paths = real_dirs_home
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)

    # First deploy to establish manifest.
    plan = build_deploy_plan(paths, dry_run=False, targets=["claude"], only=["alpha"])
    apply_deploy(paths, plan, yes=True, interactive=False)
    dest = paths.claude_skills / "alpha"
    assert dest.is_dir()

    # Edit target so checksum diverges from last deployed source checksum.
    (dest / "local-edit.txt").write_text("edited\n", encoding="utf-8")

    # Change source so destination is neither source nor previous.
    (paths.skill_root / "alpha" / "resource.txt").write_text("source-changed\n", encoding="utf-8")

    plan2 = build_deploy_plan(paths, dry_run=True, targets=["claude"], only=["alpha"])
    actions = [a for a in plan2.actions if a.skill == "alpha" and a.agent == "claude"]
    assert actions
    assert actions[0].action == "CONFLICT"


def test_deploy_unchanged(real_dirs_home):
    paths = real_dirs_home
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)
    plan = build_deploy_plan(paths, dry_run=False, targets=["claude"], only=["alpha"])
    apply_deploy(paths, plan, yes=True, interactive=False)

    plan2 = build_deploy_plan(paths, dry_run=True, targets=["claude"], only=["alpha"])
    actions = [a for a in plan2.actions if a.skill == "alpha"]
    assert actions[0].action == "UNCHANGED"

    manifest = load_deploy_manifest(paths.deploy_manifest_path)
    assert "alpha" in manifest.targets.get("claude", {})
