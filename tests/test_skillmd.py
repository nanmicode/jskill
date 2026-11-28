"""Frontmatter parser tests."""

from __future__ import annotations

from jskill.skillmd import parse_frontmatter


def test_parse_ok():
    text = "---\nname: demo\ndescription: hi\nmetadata:\n  version: 2.0.0\n---\n\n# Demo\n"
    fm = parse_frontmatter(text)
    assert fm.name == "demo"
    assert fm.description == "hi"
    assert fm.version == "2.0.0"
    assert not fm.missing
    assert fm.parse_error is None


def test_parse_missing():
    fm = parse_frontmatter("# No fence\n")
    assert fm.missing
    assert fm.parse_error


def test_parse_invalid_yaml():
    text = "---\nname: [broken\n---\n\n# x\n"
    fm = parse_frontmatter(text)
    assert fm.parse_error
    assert "invalid YAML" in fm.parse_error
