"""Add a skill into the physical skill root (~/.cursor/skills)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from jskill.config import Paths
from jskill.copyutil import copy_skill_tree
from jskill.gitutil import (
    git_current_branch,
    git_ls_remote_head,
    git_rev_parse,
    parse_source,
)
from jskill.models import SkillStatus
from jskill.registry import (
    compute_checksum,
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
    scan_skill,
    utc_now_iso,
)
from jskill.safety import (
    SafetyError,
    assert_not_backup,
    assert_not_codex_system,
    assert_under_root,
    confirm_destructive,
)


def looks_like_git_url(value: str) -> bool:
    """True for remote git URLs (and file:// clone targets)."""
    text = value.strip()
    if text.endswith(".git"):
        return True
    if text.startswith(("git@", "ssh://", "git://", "file://")):
        return True
    if text.startswith(("http://", "https://")) and (
        "github.com" in text or "gitlab.com" in text or "bitbucket.org" in text
    ):
        return True
    return False


def _derive_name(src: Path) -> str:
    name = src.name
    if name.endswith(".git"):
        name = name[:-4]
    return name


def _has_skill_md(directory: Path) -> bool:
    return (directory / "SKILL.md").is_file() or (directory / "skill.md").is_file()


def _list_candidate_skill_dirs(root: Path) -> List[str]:
    """Top-level subdirs that look like skills (have SKILL.md)."""
    if not root.is_dir():
        return []
    names: List[str] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if child.name.startswith("."):
            continue
        if child.is_dir() and not child.is_symlink() and _has_skill_md(child):
            names.append(child.name)
    return names


def _resolve_skill_source(
    src_root: Path,
    *,
    skill: Optional[str],
    name: Optional[str],
) -> Tuple[Path, str]:
    """Resolve which directory to copy and the destination skill name.

    With ``--skill``: select ``src_root / skill`` (must contain SKILL.md).
    Without: treat ``src_root`` itself as a single skill directory.
    """
    if skill:
        # Prefer direct child; also accept nested skills/<name> layout.
        candidates = [
            src_root / skill,
            src_root / "skills" / skill,
        ]
        chosen: Optional[Path] = None
        for cand in candidates:
            if cand.is_dir() and not cand.is_symlink():
                chosen = cand
                break
        if chosen is None:
            available = _list_candidate_skill_dirs(src_root)
            nested = src_root / "skills"
            if nested.is_dir():
                available = sorted(set(available + _list_candidate_skill_dirs(nested)))
            hint = (
                f" Available skills: {', '.join(available)}"
                if available
                else " No skill directories with SKILL.md were found in the source."
            )
            raise SafetyError(
                f"Skill '{skill}' not found under {src_root}.{hint}"
            )
        if not _has_skill_md(chosen):
            raise SafetyError(
                f"Selected skill directory has no SKILL.md: {chosen}"
            )
        skill_name = name or skill
        return chosen, skill_name

    # Single-skill path (existing V0.1 behavior): copy src_root as one skill.
    # If this looks like a multi-skill repo, require --skill instead of copying all.
    if not _has_skill_md(src_root):
        available = _list_candidate_skill_dirs(src_root)
        if available:
            raise SafetyError(
                f"Source has no SKILL.md at top level: {src_root}. "
                f"This looks like a multi-skill repo. "
                f"Pass --skill NAME to select one of: {', '.join(available)}"
            )

    skill_name = name or _derive_name(src_root)
    return src_root, skill_name


def _clone_git(url: str, dest: Path) -> None:
    """Shallow-clone url into dest (raises CalledProcessError on failure)."""
    subprocess.run(
        ["git", "clone", "--depth", "1", url, str(dest)],
        check=True,
        capture_output=True,
        text=True,
    )


def add_skill(
    paths: Paths,
    path_or_url: str,
    *,
    name: Optional[str] = None,
    skill: Optional[str] = None,
    yes: bool = False,
    interactive: bool = True,
) -> Tuple[str, Path]:
    """Copy or clone a skill into skill_root. Returns (name, dest_path).

    ``skill`` selects a subdirectory inside a multi-skill local path or git repo.
    Only that subdirectory is copied into the main library.
    """
    assert_not_codex_system(paths.skill_root, paths, action="add into")
    assert_not_backup(paths.skill_root, paths, action="add into")

    skill_root = paths.skill_root
    skill_root.mkdir(parents=True, exist_ok=True)

    source_label = path_or_url
    tmp_dir: Optional[Path] = None
    commit: Optional[str] = None
    branch: Optional[str] = None
    repository: Optional[str] = None
    source_type = "local"
    try:
        if looks_like_git_url(path_or_url):
            tmp_dir = Path(tempfile.mkdtemp(prefix="jskill-clone-"))
            dest_clone = tmp_dir / "repo"
            try:
                _clone_git(path_or_url, dest_clone)
            except subprocess.CalledProcessError as exc:
                detail = (exc.stderr or exc.stdout or str(exc)).strip()
                raise SafetyError(f"Git clone failed for {path_or_url}: {detail}") from exc
            src_root = dest_clone
            source_label = path_or_url
            commit = git_rev_parse(dest_clone)
            branch = git_current_branch(dest_clone)
            repository = path_or_url
            source_type = "git"
            # Fallback: some shallow clones may not expose HEAD locally.
            if not commit:
                commit = git_ls_remote_head(path_or_url)
            if not commit:
                raise SafetyError(
                    f"Git clone succeeded but could not record HEAD commit for {path_or_url}"
                )
        else:
            src_root = Path(path_or_url).expanduser().resolve()
            if not src_root.exists():
                raise SafetyError(f"Source path does not exist: {src_root}")
            if not src_root.is_dir():
                raise SafetyError(f"Source is not a directory: {src_root}")
            source_label = str(src_root)
            source_type = "path"
            # If local path is itself a git checkout, record commit when possible.
            commit = git_rev_parse(src_root)
            branch = git_current_branch(src_root)
            if commit:
                source_type = "git"
                repository = source_label

        # Resolve which skill directory to copy (may raise before any write).
        src, skill_name = _resolve_skill_source(src_root, skill=skill, name=name)
        if skill:
            source_label = f"{source_label}#{skill}"

        dest = skill_root / skill_name
        assert_under_root(dest, skill_root, action="add")

        if dest.exists() or dest.is_symlink():
            raise SafetyError(
                f"Refusing to overwrite existing skill '{skill_name}' at {dest}"
            )

        planned = [
            f"create directory {dest}",
            f"copy skill files from {src} (source: {source_label})",
            f"update registry {paths.registry_path}",
        ]
        if not confirm_destructive(
            f"Add skill '{skill_name}' into main library?",
            planned,
            yes=yes,
            interactive=interactive,
        ):
            raise SafetyError("Add aborted by user")

        # Copy only the selected skill tree (skips .git / node_modules).
        copy_skill_tree(src, dest)
        checksum = compute_checksum(dest)
        now = utc_now_iso()
        parsed = parse_source(source_label)

        # Refresh registry.
        db = load_registry(paths.registry_path)
        records = scan_all(skill_root)
        db = merge_scan_into_registry(db, records, skill_root)
        entry = db.skills.setdefault(skill_name, {"name": skill_name})
        tracked = bool(commit and (repository or parsed.repository))
        entry.update(
            {
                "source": source_label,
                "repository": repository or parsed.repository,
                "source_type": source_type or parsed.source_type,
                "commit": commit,
                "branch": branch,
                "tracked": tracked,
                "status": SkillStatus.ENABLED.value,
                "enabled": True,
                "checksum": checksum,
                "source_checksum": checksum,
                "installed_at": now,
                "updated_at": now,
                "path": str(dest),
            }
        )
        if skill:
            meta = dict(entry.get("metadata") or {})
            meta["selected_skill"] = skill
            entry["metadata"] = meta
        save_registry(paths.registry_path, db)
        return skill_name, dest
    finally:
        if tmp_dir and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
