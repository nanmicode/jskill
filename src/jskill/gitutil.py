"""Git helpers for check/update (read-only remote queries + shallow clone)."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple


@dataclass
class ParsedSource:
    """Parsed skill source string (may include #skill selector)."""

    raw: str
    repository: Optional[str] = None  # git URL without #fragment
    selected_skill: Optional[str] = None
    source_type: str = "local"  # git | path | local | unknown


_GIT_REMOTE_RE = re.compile(
    r"^(?:git@|ssh://|git://|file://|https?://).+",
    re.IGNORECASE,
)


def parse_source(source: str) -> ParsedSource:
    """Split ``url#skill`` / path sources without inventing data."""
    raw = (source or "").strip()
    if not raw or raw == "local":
        return ParsedSource(raw=raw or "local", source_type="local")

    selected = None
    base = raw
    if "#" in raw and not raw.startswith("#"):
        # Only treat trailing #name as skill selector (not URL fragments with /).
        head, _, tail = raw.rpartition("#")
        if tail and "/" not in tail and " " not in tail:
            base = head
            selected = tail

    # Only treat as git when the URL looks like an actual git remote.
    git_hosts = ("github.com", "gitlab.com", "bitbucket.org", "codeberg.org")
    is_git = False
    if base.endswith(".git") or base.startswith(("git@", "ssh://", "git://", "file://")):
        is_git = True
    elif base.startswith(("http://", "https://")) and any(h in base for h in git_hosts):
        is_git = True
    elif any(h in base for h in git_hosts):
        is_git = True
        if not base.startswith(("http://", "https://", "git@")):
            base = f"https://{base.lstrip('/')}"

    if is_git:
        return ParsedSource(
            raw=raw,
            repository=base,
            selected_skill=selected,
            source_type="git",
        )
    if base.startswith("/") or base.startswith("~") or base.startswith("."):
        return ParsedSource(
            raw=raw,
            repository=None,
            selected_skill=selected,
            source_type="path",
        )
    return ParsedSource(raw=raw, source_type="unknown")

def git_rev_parse(repo_dir: Path, ref: str = "HEAD") -> Optional[str]:
    """Return commit SHA for ref inside a local clone."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", ref],
            check=True,
            capture_output=True,
            text=True,
        )
        sha = proc.stdout.strip()
        return sha or None
    except (OSError, subprocess.CalledProcessError):
        return None


def git_current_branch(repo_dir: Path) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "--abbrev-ref", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
        branch = proc.stdout.strip()
        if not branch or branch == "HEAD":
            return None
        return branch
    except (OSError, subprocess.CalledProcessError):
        return None


def git_ls_remote_head(repository: str, ref: str = "HEAD") -> Optional[str]:
    """Query remote tip SHA (read-only). Returns None if unavailable."""
    try:
        proc = subprocess.run(
            ["git", "ls-remote", repository, ref],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    for line in proc.stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        sha = parts[0].strip()
        if len(sha) >= 7:
            return sha
    return None


def git_clone_shallow(url: str, dest: Path, *, branch: Optional[str] = None) -> None:
    """Shallow clone into dest (raises CalledProcessError)."""
    cmd = ["git", "clone", "--depth", "1"]
    if branch:
        cmd.extend(["--branch", branch])
    cmd.extend([url, str(dest)])
    subprocess.run(cmd, check=True, capture_output=True, text=True)
