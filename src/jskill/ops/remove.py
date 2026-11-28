"""Remove a skill from the main library (destructive; requires confirmation)."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from jskill.config import Paths
from jskill.copyutil import remove_tree
from jskill.registry import load_registry, save_registry, scan_all, merge_scan_into_registry
from jskill.safety import (
    SafetyError,
    assert_not_backup,
    assert_not_codex_system,
    assert_under_root,
    confirm_destructive,
    detect_self_referential_symlink,
)


def remove_skill(
    paths: Paths,
    name: str,
    *,
    yes: bool = False,
    interactive: bool = True,
) -> Tuple[str, Path]:
    """Delete skill directory from skill_root after confirmation."""
    skill_root = paths.skill_root
    target = skill_root / name

    assert_not_codex_system(target, paths, action="remove")
    assert_not_backup(target, paths, action="remove")
    assert_under_root(target, skill_root, action="remove")

    # Never remove the self-referential 'skills' symlink via this API as a "skill".
    if target.is_symlink() and detect_self_referential_symlink(target, skill_root):
        raise SafetyError(
            f"Refusing to remove self-referential symlink '{name}'. "
            "Fix manually after review; jskill will not auto-delete it."
        )

    # Forbid removing anything that resolves into codex .system.
    if target.exists() or target.is_symlink():
        try:
            resolved = target.resolve()
            assert_not_codex_system(resolved, paths, action="remove")
        except SafetyError:
            raise
        except OSError:
            pass

    if not target.exists() and not target.is_symlink():
        raise SafetyError(f"Skill not found: {name} ({target})")

    planned = [
        f"DELETE {target}",
        f"update registry {paths.registry_path}",
    ]
    if not confirm_destructive(
        f"Remove skill '{name}' from main library? This cannot be undone by jskill.",
        planned,
        yes=yes,
        interactive=interactive,
    ):
        raise SafetyError("Remove aborted by user")

    if target.is_symlink():
        target.unlink()
    else:
        remove_tree(target)

    db = load_registry(paths.registry_path)
    db.skills.pop(name, None)
    # Resync remaining.
    records = scan_all(skill_root)
    db = merge_scan_into_registry(db, records, skill_root)
    # Ensure removed name stays gone even if somehow rescanned.
    db.skills.pop(name, None)
    save_registry(paths.registry_path, db)
    return name, target
