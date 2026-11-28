"""Path guards and confirmation helpers.

Hard rules for V0.1:
- Never write under ~/.codex/skills/.system/**
- Never write under skills.backup directories
- Reject path escape via .. or symlink tricks when resolving write targets
- Destructive ops require --yes or interactive confirmation
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from jskill.config import Paths


class SafetyError(Exception):
    """Raised when an operation violates jskill safety policy."""


def _is_relative_to(path: Path, root: Path) -> bool:
    """Python 3.9-compatible Path.is_relative_to."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def normalize_for_compare(path: Path) -> Path:
    """Absolute path without requiring the target to exist."""
    return path.expanduser().absolute()


def is_codex_system_path(path: Path, paths: Paths) -> bool:
    """True if path is inside the forbidden Codex .system tree."""
    candidate = normalize_for_compare(path)
    system = normalize_for_compare(paths.codex_system)
    if candidate == system:
        return True
    return _is_relative_to(candidate, system)


def is_backup_path(path: Path, paths: Paths) -> bool:
    """True if path is inside a historical skills.backup tree."""
    candidate = normalize_for_compare(path)
    for backup in paths.backups:
        b = normalize_for_compare(backup)
        if candidate == b or _is_relative_to(candidate, b):
            return True
    return False


def assert_not_codex_system(path: Path, paths: Paths, action: str = "access") -> None:
    """Refuse any operation that touches Codex .system."""
    if is_codex_system_path(path, paths):
        raise SafetyError(
            f"Refused to {action} Codex system skills path: {path} "
            f"(protected: {paths.codex_system})"
        )


def assert_not_backup(path: Path, paths: Paths, action: str = "access") -> None:
    """Refuse writes to historical backup directories."""
    if is_backup_path(path, paths):
        raise SafetyError(f"Refused to {action} backup path: {path}")


def assert_under_root(path: Path, root: Path, action: str = "write") -> Path:
    """Ensure path resolves under root; reject escapes.

    Returns the resolved path when the parent chain exists enough to resolve.
    """
    root_res = root.expanduser().resolve()
    # Resolve path carefully: if it does not exist, resolve parent + name.
    candidate = path.expanduser()
    if candidate.exists() or candidate.is_symlink():
        resolved = candidate.resolve()
    else:
        resolved = (candidate.parent.resolve() / candidate.name)

    if resolved != root_res and not _is_relative_to(resolved, root_res):
        raise SafetyError(
            f"Refused to {action} outside allowed root.\n"
            f"  path: {resolved}\n"
            f"  root: {root_res}"
        )
    return resolved


def detect_self_referential_symlink(link: Path, skill_root: Path) -> bool:
    """True when a top-level entry symlinks back to the skill root itself."""
    if not link.is_symlink():
        return False
    try:
        target = Path(os.readlink(link))
        if not target.is_absolute():
            target = (link.parent / target)
        # Compare resolved destinations when possible.
        if link.resolve() == skill_root.resolve():
            return True
        if normalize_for_compare(target) == normalize_for_compare(skill_root):
            return True
    except OSError:
        return False
    return False


def confirm_destructive(
    prompt: str,
    planned: Sequence[str],
    *,
    yes: bool = False,
    interactive: bool = True,
) -> bool:
    """Require --yes or interactive confirmation before destructive work.

    Always prints the planned change list. Returns False if aborted.
    """
    print(prompt)
    if planned:
        print("Planned changes:")
        for item in planned:
            print(f"  - {item}")
    else:
        print("  (no file changes listed)")

    if yes:
        return True
    if not interactive:
        print("Aborted: confirmation required (pass --yes).")
        return False
    try:
        answer = input("Type 'yes' to continue: ").strip().lower()
    except EOFError:
        print("Aborted: no interactive input.")
        return False
    if answer != "yes":
        print("Aborted.")
        return False
    return True


def guarded_write_targets(
    targets: Iterable[Path],
    paths: Paths,
    *,
    allowed_roots: Optional[List[Path]] = None,
) -> List[Path]:
    """Validate a batch of write targets against safety policy."""
    out: List[Path] = []
    for t in targets:
        assert_not_codex_system(t, paths, action="write")
        assert_not_backup(t, paths, action="write")
        if allowed_roots:
            ok = False
            last_err: Optional[Exception] = None
            for root in allowed_roots:
                try:
                    out.append(assert_under_root(t, root, action="write"))
                    ok = True
                    break
                except SafetyError as exc:
                    last_err = exc
            if not ok and last_err:
                raise last_err
        else:
            out.append(normalize_for_compare(t))
    return out
