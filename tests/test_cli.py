"""CLI smoke tests using Typer's CliRunner (fixture HOME only)."""

from __future__ import annotations

from typer.testing import CliRunner

from jskill.cli import app

runner = CliRunner()


def test_cli_status(fake_home, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    result = runner.invoke(app, ["status", "--quick"])
    assert result.exit_code == 0, result.output
    assert "jskill status" in result.output
    assert "Codex" in result.output or "codex" in result.output


def test_cli_list_and_info(fake_home, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert "alpha" in result.output

    result = runner.invoke(app, ["info", "alpha"])
    assert result.exit_code == 0, result.output
    assert "alpha" in result.output


def test_cli_audit(fake_home, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    result = runner.invoke(app, ["audit"])
    assert result.exit_code == 0, result.output
    assert "self_referential_symlink" in result.output
    assert "CRITICAL" in result.output


def test_cli_add_skill_option(fake_home, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    repo = tmp_path / "repo"
    skill = repo / "design-mobile-apps"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: design-mobile-apps\ndescription: x\n---\n\n# x\n",
        encoding="utf-8",
    )
    result = runner.invoke(
        app,
        ["add", str(repo), "--skill", "design-mobile-apps", "--yes"],
    )
    assert result.exit_code == 0, result.output
    assert "design-mobile-apps" in result.output
    assert (fake_home.skill_root / "design-mobile-apps" / "SKILL.md").is_file()


def test_cli_deploy_dry_run_default(fake_home, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    result = runner.invoke(app, ["deploy"])
    assert result.exit_code == 0, result.output
    assert "DRY-RUN" in result.output
    assert "Blocked" in result.output or "blocked" in result.output.lower()


def test_cli_deploy_apply_blocked_on_symlink_topology(fake_home, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    result = runner.invoke(app, ["deploy", "claude", "--apply", "--yes"])
    assert result.exit_code == 1
    assert "blocked" in result.output.lower()


def test_cli_json_outputs(fake_home, monkeypatch):
    monkeypatch.setenv("HOME", str(fake_home.home))
    for args in (
        ["status", "--quick", "--json"],
        ["list", "--json"],
        ["audit", "--json"],
        ["check", "--json"],
        ["deploy", "--json"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, (args, result.output)
        assert result.output.strip().startswith("{") or result.output.strip().startswith(
            "["
        )
