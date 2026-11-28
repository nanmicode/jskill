"""Audit and status against fixture topology."""

from __future__ import annotations

from jskill.audit import audit_paths, summarize_findings
from jskill.registry import scan_all
from jskill.status import build_status


def test_audit_finds_baseline_issues(fake_home):
    findings = audit_paths(fake_home)
    codes = {f.code for f in findings}
    assert "self_referential_symlink" in codes
    assert "invalid_frontmatter" in codes
    assert "name_mismatch" in codes
    assert "script_present" in codes
    assert "git_dir" in codes

    critical = [f for f in findings if f.severity == "CRITICAL"]
    assert any(f.code == "self_referential_symlink" for f in critical)

    # no-fm should be invalid frontmatter
    assert any(f.skill == "no-fm" and f.code == "invalid_frontmatter" for f in findings)
    # stitch-demo mismatch
    assert any(f.skill == "stitch-demo" and f.code == "name_mismatch" for f in findings)


def test_audit_does_not_modify_skills(fake_home):
    skill_md = fake_home.skill_root / "alpha" / "SKILL.md"
    before = skill_md.read_text(encoding="utf-8")
    audit_paths(fake_home)
    assert skill_md.read_text(encoding="utf-8") == before


def test_status_counts(fake_home):
    report = build_status(fake_home, deep=False)
    # alpha, beta, stitch-demo, no-fm, noisy = 5 with SKILL.md
    assert report.main_count == 5
    assert report.agents["claude"].kind == "symlink"
    assert report.agents["agents"].kind == "symlink"
    assert report.agents["claude"].skill_count == 5
    assert report.codex_user_count == 0
    assert report.codex_system_count == 2
    assert any("self-referential" in x for x in report.inconsistencies)
    assert any("copy-deploy" in x for x in report.inconsistencies)


def test_scan_all_skips_kits_but_sees_symlink(fake_home):
    records = scan_all(fake_home.skill_root)
    names = {r.name for r in records}
    assert ".kits" not in names
    assert "skills" in names  # self-ref symlink entry
    assert "alpha" in names
