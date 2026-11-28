"""Safe directory copy for deploy/add (skips .git, node_modules, etc.)."""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path
from typing import Iterable, List, Set, Tuple

from jskill.config import COPY_SKIP_NAMES, COPY_SKIP_SUFFIXES


def should_skip_name(name: str) -> bool:
    if name in COPY_SKIP_NAMES:
        return True
    if name.endswith(tuple(COPY_SKIP_SUFFIXES)):
        return True
    return False


def iter_copy_plan(src: Path, dest: Path) -> List[Tuple[Path, Path]]:
    """Build (src_file, dest_file) pairs for a skill tree copy."""
    plan: List[Tuple[Path, Path]] = []
    if not src.is_dir():
        return plan
    for root, dirs, files in os.walk(src, followlinks=False):
        root_path = Path(root)
        # Prune skip dirs.
        dirs[:] = [d for d in dirs if not should_skip_name(d)]
        rel = root_path.relative_to(src)
        dest_root = dest / rel if rel.parts else dest
        for fn in files:
            if should_skip_name(fn):
                continue
            sp = root_path / fn
            if sp.is_symlink():
                # Do not copy symlinks in V0.1 (avoid escaping).
                continue
            plan.append((sp, dest_root / fn))
    return plan


def copy_skill_tree(src: Path, dest: Path) -> int:
    """Copy skill directory contents to dest. Returns number of files copied.

    Preserves file permission bits in a reasonable way via shutil.copy2.
    Does not follow symlinks. Creates dest as a real directory.
    """
    if dest.exists() and dest.is_symlink():
        raise ValueError(f"Refusing to copy into symlink destination: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src_file, dest_file in iter_copy_plan(src, dest):
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dest_file, follow_symlinks=False)
        copied += 1
    return copied


def remove_tree(path: Path) -> None:
    """Remove a real directory tree (refuses symlinks)."""
    if path.is_symlink():
        raise ValueError(f"Refusing to rmtree symlink: {path}")
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()
