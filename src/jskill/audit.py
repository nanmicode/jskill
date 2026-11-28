"""Read-only skill audit — report only, never auto-fix."""

from __future__ import annotations

import os
import stat
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set

from jskill.config import COPY_SKIP_NAMES, Paths
from jskill.models import AuditFinding, SkillRecord
from jskill.registry import iter_skill_entries, measure_tree, scan_all
from jskill.safety import detect_self_referential_symlink, is_codex_system_path
from jskill.skillmd import parse_frontmatter, read_skill_md

# Files larger than this are WARNING (bytes).
LARGE_FILE_BYTES = 1_000_000


def _find_scripts_and_noise(skill_dir: Path) -> Dict[str, List[str]]:
    """Collect script / .git / node_modules / large file paths (no follow)."""
    scripts: List[str] = []
    large: List[str] = []
    git_hits: List[str] = []
    node_hits: List[str] = []
    nested_skills: List[str] = []

    if skill_dir.is_symlink() or not skill_dir.is_dir():
        return {
            "scripts": scripts,
            "large": large,
            "git": git_hits,
            "node_modules": node_hits,
            "nested_skills": nested_skills,
        }

    for root, dirs, files in os.walk(skill_dir, followlinks=False):
        root_path = Path(root)
        rel_root = root_path.relative_to(skill_dir)

        if ".git" in dirs:
            git_hits.append(str(root_path / ".git"))
        if "node_modules" in dirs:
            node_hits.append(str(root_path / "node_modules"))

        # Nested SKILL.md below depth 0 (exclude root skill itself).
        if rel_root.parts and "SKILL.md" in files:
            nested_skills.append(str(root_path / "SKILL.md"))

        # Do not descend into noisy dirs (still recorded above).
        dirs[:] = [d for d in dirs if d not in COPY_SKIP_NAMES and d != ".git"]

        for fn in files:
            fp = root_path / fn
            if fp.is_symlink():
                continue
            try:
                st = fp.lstat()
            except OSError:
                continue
            if fn.endswith(".sh") or (st.st_mode & stat.S_IXUSR):
                # Count shell scripts and user-executable files.
                if fn.endswith(".sh") or not fn.endswith(
                    (".md", ".json", ".txt", ".yml", ".yaml", ".toml", ".d.ts")
                ):
                    if fn.endswith(".sh") or (
                        st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                        and fp.suffix in {".sh", ".py", ".js", ".mjs", ".ts", ""}
                    ):
                        scripts.append(str(fp))
            if st.st_size >= LARGE_FILE_BYTES:
                large.append(f"{fp} ({st.st_size} bytes)")

    return {
        "scripts": scripts,
        "large": large,
        "git": git_hits,
        "node_modules": node_hits,
        "nested_skills": nested_skills,
    }


def audit_paths(paths: Paths) -> List[AuditFinding]:
    """Run full audit against configured paths (read-only)."""
    findings: List[AuditFinding] = []
    skill_root = paths.skill_root

    # CRITICAL: refuse / detect .system write attempts is runtime; here we only note presence.
    if paths.codex_system.exists():
        findings.append(
            AuditFinding(
                severity="INFO",
                code="codex_system_present",
                message="Codex .system skills present (read-only; never modified by jskill)",
                path=str(paths.codex_system),
            )
        )

    # Path escape / unexpected roots — informational if skill_root missing.
    if not skill_root.exists():
        findings.append(
            AuditFinding(
                severity="CRITICAL",
                code="skill_root_missing",
                message=f"Skill root does not exist: {skill_root}",
                path=str(skill_root),
            )
        )
        return findings

    # Top-level self-referential / odd symlinks.
    names_seen: Dict[str, List[str]] = defaultdict(list)
    fm_names: Dict[str, List[str]] = defaultdict(list)

    for entry in iter_skill_entries(skill_root):
        if entry.name == ".kits":
            findings.append(
                AuditFinding(
                    severity="INFO",
                    code="kits_dir",
                    message=".kits directory present (not treated as a deployable skill)",
                    path=str(entry),
                )
            )
            continue

        if entry.is_symlink():
            if detect_self_referential_symlink(entry, skill_root):
                findings.append(
                    AuditFinding(
                        severity="CRITICAL",
                        code="self_referential_symlink",
                        message=f"Self-referential symlink: {entry.name} -> skill root",
                        skill=entry.name,
                        path=str(entry),
                        details={"target": os.readlink(entry)},
                    )
                )
            else:
                findings.append(
                    AuditFinding(
                        severity="WARNING",
                        code="top_level_symlink",
                        message=f"Top-level symlink skill entry: {entry.name}",
                        skill=entry.name,
                        path=str(entry),
                        details={"target": os.readlink(entry)},
                    )
                )
            names_seen[entry.name].append(str(entry))
            continue

        if not entry.is_dir():
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="non_directory_entry",
                    message=f"Non-directory top-level entry: {entry.name}",
                    path=str(entry),
                )
            )
            continue

        names_seen[entry.name.lower()].append(entry.name)

        # Path escape check: entry must stay under skill_root.
        try:
            entry.resolve().relative_to(skill_root.resolve())
        except ValueError:
            findings.append(
                AuditFinding(
                    severity="CRITICAL",
                    code="path_escape",
                    message=f"Skill path resolves outside skill root: {entry}",
                    skill=entry.name,
                    path=str(entry),
                )
            )
            continue

        # Guard: never treat codex .system as a skill root entry (shouldn't happen).
        if is_codex_system_path(entry, paths):
            findings.append(
                AuditFinding(
                    severity="CRITICAL",
                    code="system_access_attempt",
                    message="Skill entry points at Codex .system (forbidden)",
                    skill=entry.name,
                    path=str(entry),
                )
            )
            continue

        skill_md_path, text = read_skill_md(entry)
        if skill_md_path is None or text is None:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="missing_skill_md",
                    message="Missing SKILL.md",
                    skill=entry.name,
                    path=str(entry),
                )
            )
        else:
            fm = parse_frontmatter(text)
            if fm.missing or fm.parse_error:
                findings.append(
                    AuditFinding(
                        severity="WARNING",
                        code="invalid_frontmatter",
                        message=fm.parse_error or "missing YAML frontmatter",
                        skill=entry.name,
                        path=str(skill_md_path),
                    )
                )
            else:
                if fm.name:
                    fm_names[fm.name].append(entry.name)
                    if fm.name != entry.name:
                        findings.append(
                            AuditFinding(
                                severity="WARNING",
                                code="name_mismatch",
                                message=(
                                    f"Directory name '{entry.name}' != "
                                    f"frontmatter name '{fm.name}'"
                                ),
                                skill=entry.name,
                                path=str(skill_md_path),
                                details={"frontmatter_name": fm.name},
                            )
                        )
                findings.append(
                    AuditFinding(
                        severity="INFO",
                        code="skill_meta",
                        message="Skill metadata",
                        skill=entry.name,
                        path=str(entry),
                        details={
                            "source": (
                                (fm.raw.get("metadata") or {}).get("source")
                                if isinstance(fm.raw.get("metadata"), dict)
                                else fm.raw.get("source")
                            )
                            or "local",
                            "version": fm.version,
                            "frontmatter_name": fm.name,
                        },
                    )
                )

        noise = _find_scripts_and_noise(entry)
        for p in noise["scripts"]:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="script_present",
                    message="Shell/executable script present (never auto-executed)",
                    skill=entry.name,
                    path=p,
                )
            )
        for p in noise["git"]:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="git_dir",
                    message=".git directory inside skill",
                    skill=entry.name,
                    path=p,
                )
            )
        for p in noise["node_modules"]:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="node_modules",
                    message="node_modules present",
                    skill=entry.name,
                    path=p,
                )
            )
        for p in noise["large"]:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="large_file",
                    message="Large file (>= 1MB)",
                    skill=entry.name,
                    path=p,
                )
            )
        for p in noise["nested_skills"]:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="nested_skill",
                    message="Nested SKILL.md found",
                    skill=entry.name,
                    path=p,
                )
            )

        file_count, size_bytes, mtime = measure_tree(entry)
        findings.append(
            AuditFinding(
                severity="INFO",
                code="skill_stats",
                message="Skill size stats",
                skill=entry.name,
                path=str(entry),
                details={
                    "file_count": file_count,
                    "size_bytes": size_bytes,
                    "mtime": mtime,
                },
            )
        )

    # Duplicate directory names (case-insensitive).
    for key, vals in names_seen.items():
        uniq = sorted(set(vals))
        if len(uniq) > 1:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="duplicate_skill",
                    message=f"Duplicate skill names (case variants): {', '.join(uniq)}",
                    details={"names": uniq},
                )
            )

    # Duplicate frontmatter names across skills.
    for fm_name, dirs in fm_names.items():
        if len(dirs) > 1:
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    code="duplicate_frontmatter_name",
                    message=f"Frontmatter name '{fm_name}' used by: {', '.join(dirs)}",
                    details={"frontmatter_name": fm_name, "dirs": dirs},
                )
            )

    # Deploy-target topology notes (symlink vs real).
    for label, target in paths.deploy_targets.items():
        if target.is_symlink():
            findings.append(
                AuditFinding(
                    severity="INFO",
                    code="deploy_target_symlink",
                    message=(
                        f"{label} skills path is a symlink; copy-deploy --apply "
                        "is blocked until it is a real directory"
                    ),
                    path=str(target),
                    details={"target": os.readlink(target)},
                )
            )
        elif not target.exists():
            findings.append(
                AuditFinding(
                    severity="INFO",
                    code="deploy_target_missing",
                    message=f"{label} skills path does not exist yet",
                    path=str(target),
                )
            )

    return findings


def summarize_findings(findings: List[AuditFinding]) -> Dict[str, int]:
    counts = {"CRITICAL": 0, "WARNING": 0, "INFO": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    return counts
