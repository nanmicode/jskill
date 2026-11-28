"""Read-only update checks against recorded git source / checksums.

check never writes the registry. Use ``jskill track`` to create baselines.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

from jskill.config import Paths
from jskill.gitutil import git_ls_remote_head, parse_source
from jskill.models import CheckState
from jskill.registry import compute_checksum, load_registry, scan_all


@dataclass
class CheckResult:
    name: str
    state: str
    source: str = ""
    repository: Optional[str] = None
    local_commit: Optional[str] = None
    remote_commit: Optional[str] = None
    local_checksum: Optional[str] = None
    source_checksum: Optional[str] = None
    tracked: bool = False
    message: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


def is_tracked_entry(entry: Optional[dict]) -> bool:
    """True when registry has an explicit tracked baseline (commit + repo)."""
    if not entry:
        return False
    if entry.get("tracked") is True and entry.get("commit") and (
        entry.get("repository") or parse_source(str(entry.get("source") or "")).repository
    ):
        return True
    # Backward compatible: commit + repository implies tracked even if flag missing.
    if entry.get("commit") and (
        entry.get("repository") or parse_source(str(entry.get("source") or "")).repository
    ):
        return True
    return False


def check_skill(paths: Paths, name: str, entry: Optional[dict] = None) -> CheckResult:
    """Check one installed skill (never modifies files or registry)."""
    db = load_registry(paths.registry_path)
    entry = entry if entry is not None else db.skills.get(name)
    skill_dir = paths.skill_root / name

    if entry is None and not (skill_dir.exists() or skill_dir.is_symlink()):
        return CheckResult(
            name=name,
            state=CheckState.LOCAL_ONLY.value,
            message="Skill not found in registry or library",
        )

    source = (entry or {}).get("source") or "local"
    parsed = parse_source(source)
    repository = (entry or {}).get("repository") or parsed.repository
    local_commit = (entry or {}).get("commit")
    source_checksum = (entry or {}).get("source_checksum")
    tracked = is_tracked_entry(entry)

    local_checksum = None
    if skill_dir.is_dir() and not skill_dir.is_symlink():
        local_checksum = compute_checksum(skill_dir)

    # Reliable remote source? Prefer repository field, fall back to source parse.
    repo_parsed = parse_source(repository) if repository else parsed
    has_git = bool(repository) and (
        repo_parsed.source_type == "git" or parsed.source_type == "git"
    )

    if not has_git:
        return CheckResult(
            name=name,
            state=CheckState.LOCAL_ONLY.value,
            source=source,
            repository=repository,
            local_commit=local_commit,
            local_checksum=local_checksum,
            source_checksum=source_checksum,
            tracked=False,
            message="No reliable remote git source; local-only skill",
        )

    # Has git source but no baseline commit → UNTRACKED (do not hit network).
    if not tracked or not local_commit:
        return CheckResult(
            name=name,
            state=CheckState.UNTRACKED.value,
            source=source,
            repository=repository,
            local_commit=local_commit,
            local_checksum=local_checksum,
            source_checksum=source_checksum,
            tracked=False,
            message="Git source present but no installed commit baseline — run: jskill track "
            + name,
        )

    # Tracked: local content drift vs last installed checksum.
    if (
        local_checksum
        and source_checksum
        and local_checksum != source_checksum
    ):
        return CheckResult(
            name=name,
            state=CheckState.LOCAL_CHANGED.value,
            source=source,
            repository=repository,
            local_commit=local_commit,
            local_checksum=local_checksum,
            source_checksum=source_checksum,
            tracked=True,
            message="Local content differs from last installed checksum",
        )

    remote = git_ls_remote_head(repository)
    if not remote:
        return CheckResult(
            name=name,
            state=CheckState.SOURCE_UNAVAILABLE.value,
            source=source,
            repository=repository,
            local_commit=local_commit,
            local_checksum=local_checksum,
            source_checksum=source_checksum,
            tracked=True,
            message="Could not query remote (network or git ls-remote failed)",
        )

    if remote == local_commit:
        return CheckResult(
            name=name,
            state=CheckState.UP_TO_DATE.value,
            source=source,
            repository=repository,
            local_commit=local_commit,
            remote_commit=remote,
            local_checksum=local_checksum,
            source_checksum=source_checksum,
            tracked=True,
            message="Installed commit matches remote HEAD",
        )

    return CheckResult(
        name=name,
        state=CheckState.UPDATE_AVAILABLE.value,
        source=source,
        repository=repository,
        local_commit=local_commit,
        remote_commit=remote,
        local_checksum=local_checksum,
        source_checksum=source_checksum,
        tracked=True,
        message="Remote HEAD differs from installed commit",
    )


def check_all(paths: Paths, names: Optional[List[str]] = None) -> List[CheckResult]:
    """Check all registry skills (or a subset). Read-only — never writes."""
    db = load_registry(paths.registry_path)
    targets = names or sorted(db.skills.keys())
    if not targets:
        targets = [
            r.name
            for r in scan_all(paths.skill_root)
            if r.has_skill_md and not r.is_symlink
        ]

    results: List[CheckResult] = []
    for name in targets:
        results.append(check_skill(paths, name, db.skills.get(name)))
    return results


def summarize_checks(results: List[CheckResult]) -> Dict[str, int]:
    counts: Dict[str, int] = {s.value: 0 for s in CheckState}
    for r in results:
        counts[r.state] = counts.get(r.state, 0) + 1
    return counts
