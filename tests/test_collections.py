"""Collection CRUD + install dry-run tests."""

from __future__ import annotations

import pytest

from jskill.ops.collection import (
    add_to_collection,
    collection_info,
    create_collection,
    install_collection,
    list_collections,
    remove_from_collection,
)
from jskill.registry import load_registry, merge_scan_into_registry, save_registry, scan_all
from jskill.safety import SafetyError


def test_collection_create_add_remove_info(fake_home):
    db = load_registry(fake_home.registry_path)
    db = merge_scan_into_registry(db, scan_all(fake_home.skill_root), fake_home.skill_root)
    save_registry(fake_home.registry_path, db)

    create_collection(fake_home, "ios-dev", description="iOS work")
    assert "ios-dev" in list_collections(fake_home)
    add_to_collection(fake_home, "ios-dev", "alpha")
    add_to_collection(fake_home, "ios-dev", "beta")
    info = collection_info(fake_home, "ios-dev")
    assert info["skills"] == ["alpha", "beta"]
    remove_from_collection(fake_home, "ios-dev", "beta")
    assert collection_info(fake_home, "ios-dev")["skills"] == ["alpha"]


def test_collection_add_unknown_skill(fake_home):
    create_collection(fake_home, "x")
    with pytest.raises(SafetyError, match="not found"):
        add_to_collection(fake_home, "x", "nope")


def test_collection_install_dry_run(real_dirs_home):
    paths = real_dirs_home
    db = load_registry(paths.registry_path)
    db = merge_scan_into_registry(db, scan_all(paths.skill_root), paths.skill_root)
    save_registry(paths.registry_path, db)
    create_collection(paths, "pack")
    add_to_collection(paths, "pack", "alpha")
    result = install_collection(
        paths, "pack", targets=["claude"], dry_run=True, yes=True
    )
    assert result["dry_run"] is True
    assert "alpha" in result["skills"]
    assert any(a["skill"] == "alpha" for a in result["actions"])
