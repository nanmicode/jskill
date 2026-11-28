"""jskill CLI entrypoint (Typer)."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table

from jskill import __version__
from jskill.audit import audit_paths, summarize_findings
from jskill.config import default_paths, load_optional_overrides
from jskill.ops.add import add_skill
from jskill.ops.backup import create_backup
from jskill.ops.check import check_all, summarize_checks
from jskill.ops.collection import (
    add_to_collection,
    collection_info,
    create_collection,
    install_collection,
    list_collections,
    remove_from_collection,
)
from jskill.ops.deploy import apply_deploy, build_deploy_plan
from jskill.ops.enable_disable import disable_skill, enable_skill
from jskill.ops.remove import remove_skill
from jskill.ops.restore import apply_restore, build_restore_plan
from jskill.ops.track import track_all, track_skill
from jskill.ops.update import apply_update, build_update_plan
from jskill.registry import (
    load_registry,
    merge_scan_into_registry,
    save_registry,
    scan_all,
    scan_skill,
)
from jskill.safety import SafetyError
from jskill.status import build_status

app = typer.Typer(
    name="jskill",
    help="Local package manager for AI Agent Skills (Cursor / Claude / Agents / Codex).",
    add_completion=False,
    no_args_is_help=True,
)
collection_app = typer.Typer(help="Manage named skill collections.")
app.add_typer(collection_app, name="collection")
console = Console()


def _paths():
    return load_optional_overrides(default_paths())


def _refresh_registry():
    paths = _paths()
    db = load_registry(paths.registry_path)
    records = scan_all(paths.skill_root)
    db = merge_scan_into_registry(db, records, paths.skill_root)
    save_registry(paths.registry_path, db)
    return paths, db, records


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"jskill {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        help="Show version and exit.",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """jskill — manage AI Skills across coding agents."""


# ----- status / list / info / audit -----


@app.command("status")
def status_cmd(
    json_out: bool = typer.Option(False, "--json", help="Machine-readable output."),
    quick: bool = typer.Option(
        False, "--quick", help="Skip deep check/audit summaries (faster)."
    ),
) -> None:
    """Show library, targets, updates, audit, and collections overview."""
    paths = _paths()
    report = build_status(paths, deep=not quick)
    if json_out:
        console.print_json(
            data={
                "version": __version__,
                "skill_root": report.skill_root,
                "main_count": report.main_count,
                "registry_entries": report.registry_entries,
                "codex_user_count": report.codex_user_count,
                "codex_system_count": report.codex_system_count,
                "updates_available": report.updates_available,
                "local_changed": report.local_changed,
                "audit_counts": report.audit_counts,
                "collection_count": report.collection_count,
                "last_backup": report.last_backup,
                "inconsistencies": report.inconsistencies,
                "agents": {
                    k: {
                        "path": v.path,
                        "kind": v.kind,
                        "skill_count": v.skill_count,
                        "manifest_count": v.manifest_count,
                        "notes": v.notes,
                    }
                    for k, v in report.agents.items()
                },
            }
        )
        return

    console.print(f"[bold]jskill status[/bold]  (v{__version__})")
    console.print(f"Main Library: {report.skill_root}")
    console.print(
        f"Skills: {report.main_count}  |  Registry: {report.registry_entries}  |  "
        f"Collections: {report.collection_count}"
    )
    if report.last_backup:
        console.print(f"Last backup: {report.last_backup}")
    console.print()

    table = Table(title="Targets")
    table.add_column("Agent")
    table.add_column("Kind")
    table.add_column("On disk", justify="right")
    table.add_column("Manifest", justify="right")
    table.add_column("Notes")
    for key in ("cursor", "claude", "agents", "codex"):
        v = report.agents[key]
        notes = "; ".join(v.notes) if v.notes else ""
        table.add_row(
            key, v.kind, str(v.skill_count), str(v.manifest_count), notes
        )
    console.print(table)
    console.print(
        f"Codex system skills: {report.codex_system_count} (protected)"
    )
    console.print(
        f"Updates available: {report.updates_available}  |  "
        f"Local changed: {report.local_changed}"
    )
    if report.audit_counts:
        console.print(
            "Audit: "
            f"CRITICAL={report.audit_counts.get('CRITICAL', 0)}  "
            f"WARNING={report.audit_counts.get('WARNING', 0)}  "
            f"INFO={report.audit_counts.get('INFO', 0)}"
        )
    if report.inconsistencies:
        console.print("\n[yellow]Inconsistencies[/yellow]")
        for item in report.inconsistencies:
            console.print(f"  - {item}")


@app.command("list")
def list_cmd(
    all_entries: bool = typer.Option(False, "--all"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """List skills in the main library / registry."""
    paths, db, records = _refresh_registry()
    status_map = {
        name: (data.get("status") or "enabled") for name, data in db.skills.items()
    }
    rows = []
    for rec in records:
        st = status_map.get(rec.name, "enabled")
        if not all_entries and st == "disabled":
            continue
        if not all_entries and (rec.is_symlink or not rec.has_skill_md):
            continue
        reg = db.skills.get(rec.name) or {}
        rows.append(
            {
                "name": rec.name,
                "status": st,
                "version": reg.get("version") or rec.version or "",
                "source": reg.get("source") or rec.source,
                "commit": (reg.get("commit") or "")[:8],
                "has_skill_md": rec.has_skill_md,
            }
        )
    if json_out:
        console.print_json(data=rows)
        return
    table = Table(title=f"Skills ({len(rows)})")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Version")
    table.add_column("Source")
    table.add_column("Commit")
    for r in rows:
        table.add_row(
            r["name"], r["status"], str(r["version"]), str(r["source"]), r["commit"]
        )
    console.print(table)


@app.command("info")
def info_cmd(
    name: str = typer.Argument(...),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Show details for one skill."""
    paths, db, _ = _refresh_registry()
    entry = paths.skill_root / name
    if not entry.exists() and not entry.is_symlink():
        console.print(f"[red]Skill not found:[/red] {name}")
        raise typer.Exit(code=1)
    rec = scan_skill(entry)
    reg = db.skills.get(name, {})
    payload = {
        "name": rec.name,
        "path": rec.path,
        "source": reg.get("source") or rec.source,
        "repository": reg.get("repository"),
        "source_type": reg.get("source_type"),
        "commit": reg.get("commit"),
        "branch": reg.get("branch"),
        "version": reg.get("version") or rec.version,
        "category": reg.get("category") or rec.category,
        "status": reg.get("status") or rec.status,
        "description": reg.get("description") or rec.description,
        "frontmatter_name": reg.get("frontmatter_name") or rec.frontmatter_name,
        "checksum": reg.get("checksum") or rec.checksum,
        "source_checksum": reg.get("source_checksum"),
        "installed_at": reg.get("installed_at"),
        "updated_at": reg.get("updated_at"),
        "installed_targets": reg.get("installed_targets") or [],
        "file_count": reg.get("file_count") or rec.file_count,
        "size_bytes": reg.get("size_bytes") or rec.size_bytes,
        "last_audit": reg.get("last_audit"),
        "metadata": reg.get("metadata") or rec.metadata,
    }
    if json_out:
        console.print_json(data=payload)
        return
    console.print(f"[bold]{payload['name']}[/bold]")
    for key, val in payload.items():
        if key == "name":
            continue
        console.print(f"  {key}: {val}")


@app.command("audit")
def audit_cmd(
    json_out: bool = typer.Option(False, "--json"),
    severity: Optional[str] = typer.Option(None, "--severity"),
) -> None:
    """Audit skill root — report only, never auto-fix."""
    paths = _paths()
    findings = audit_paths(paths)
    db = load_registry(paths.registry_path)
    records = scan_all(paths.skill_root)
    db = merge_scan_into_registry(db, records, paths.skill_root)
    from jskill.registry import utc_now_iso

    stamp = utc_now_iso()
    for name in db.skills:
        db.skills[name]["last_audit"] = stamp
    save_registry(paths.registry_path, db)

    if severity:
        findings = [f for f in findings if f.severity == severity.upper()]
    counts = summarize_findings(findings)
    if json_out:
        console.print_json(
            data={"counts": counts, "findings": [f.to_dict() for f in findings]}
        )
        return
    console.print(
        f"[bold]jskill audit[/bold]  "
        f"CRITICAL={counts.get('CRITICAL', 0)}  "
        f"WARNING={counts.get('WARNING', 0)}  "
        f"INFO={counts.get('INFO', 0)}"
    )
    order = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}
    for f in sorted(
        findings, key=lambda x: (order.get(x.severity, 9), x.code, x.skill or "")
    ):
        if f.severity == "INFO" and f.code in {"skill_meta", "skill_stats"}:
            continue
        color = {"CRITICAL": "red", "WARNING": "yellow", "INFO": "cyan"}.get(
            f.severity, "white"
        )
        loc = f.skill or f.path or ""
        console.print(
            f"[{color}]{f.severity}[/{color}] {f.code}: {f.message}  ({loc})"
        )


# ----- add / remove / enable / disable -----


@app.command("add")
def add_cmd(
    path_or_git_url: str = typer.Argument(...),
    name: Optional[str] = typer.Option(None, "--name"),
    skill: Optional[str] = typer.Option(None, "--skill"),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    """Add a skill into the main library."""
    paths = _paths()
    try:
        skill_name, dest = add_skill(
            paths,
            path_or_git_url,
            name=name,
            skill=skill,
            yes=yes,
            interactive=not yes,
        )
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Add failed:[/red] {exc}")
        raise typer.Exit(code=1)
    console.print(f"[green]Added[/green] {skill_name} -> {dest}")


@app.command("remove")
def remove_cmd(
    name: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    """Remove a skill from the main library (destructive)."""
    paths = _paths()
    try:
        skill_name, dest = remove_skill(
            paths, name, yes=yes, interactive=not yes
        )
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Removed[/green] {skill_name} ({dest})")


@app.command("enable")
def enable_cmd(name: str = typer.Argument(...)) -> None:
    paths = _paths()
    try:
        enable_skill(paths, name)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Enabled[/green] {name}")


@app.command("disable")
def disable_cmd(name: str = typer.Argument(...)) -> None:
    paths = _paths()
    try:
        disable_skill(paths, name)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[yellow]Disabled[/yellow] {name}")


# ----- check / update -----


@app.command("check")
def check_cmd(
    name: Optional[str] = typer.Argument(None),
    json_out: bool = typer.Option(False, "--json"),
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--no-dry-run",
        help="Check is always read-only; flag kept for UX consistency.",
    ),
) -> None:
    """Check installed skills for remote updates (read-only; never writes registry)."""
    _ = dry_run
    paths = _paths()
    # Intentionally do NOT refresh/write registry — check is read-only.
    results = check_all(paths, [name] if name else None)
    summary = summarize_checks(results)
    if json_out:
        console.print_json(
            data={"summary": summary, "results": [r.to_dict() for r in results]}
        )
        return
    console.print("[bold]jskill check[/bold] (read-only)")
    table = Table()
    table.add_column("Skill")
    table.add_column("State")
    table.add_column("Tracked")
    table.add_column("Local")
    table.add_column("Remote")
    table.add_column("Message")
    for r in results:
        table.add_row(
            r.name,
            r.state,
            "yes" if r.tracked else "no",
            (r.local_commit or "")[:8],
            (r.remote_commit or "")[:8],
            r.message,
        )
    console.print(table)
    console.print(
        "Summary: "
        + ", ".join(f"{k}={v}" for k, v in summary.items() if v)
    )
    if summary.get("UNTRACKED"):
        console.print(
            "[cyan]Tip:[/cyan] run [bold]jskill track NAME[/bold] or "
            "[bold]jskill track --all[/bold] to create update baselines."
        )


@app.command("track")
def track_cmd(
    name: Optional[str] = typer.Argument(None, help="Skill name (omit with --all)"),
    all_skills: bool = typer.Option(False, "--all", help="Track every skill"),
    yes: bool = typer.Option(False, "--yes"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Create remote-update baselines in the registry (does not modify skill files)."""
    paths = _paths()
    try:
        if all_skills:
            results = track_all(paths, yes=yes, interactive=not yes)
        elif name:
            results = [track_skill(paths, name, yes=yes, interactive=not yes)]
        else:
            console.print("Specify a skill name or pass --all")
            raise typer.Exit(code=1)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    if json_out:
        console.print_json(data=[r.__dict__ for r in results])
        return
    table = Table(title="Track results")
    table.add_column("Skill")
    table.add_column("Outcome")
    table.add_column("Commit")
    table.add_column("Message")
    for r in results:
        table.add_row(r.name, r.outcome, (r.commit or "")[:12], r.message)
    console.print(table)


@app.command("update")
def update_cmd(
    name: Optional[str] = typer.Argument(None),
    all_skills: bool = typer.Option(False, "--all", help="Update all eligible skills"),
    dry_run: bool = typer.Option(True, "--dry-run/--apply"),
    yes: bool = typer.Option(False, "--yes"),
    force: bool = typer.Option(
        False, "--force", help="Overwrite LOCAL_CHANGED skills (dangerous)"
    ),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Update skills from recorded git sources (default dry-run)."""
    paths = _paths()
    _refresh_registry()
    if name:
        names = [name]
    elif all_skills:
        names = None
    else:
        console.print("Specify a skill name or pass --all")
        raise typer.Exit(code=1)

    plan = build_update_plan(paths, names, dry_run=dry_run, force=force)
    if json_out:
        console.print_json(
            data={
                "dry_run": dry_run,
                "items": [i.__dict__ for i in plan.items],
            }
        )
        if dry_run:
            return

    table = Table(title=f"Update ({'DRY-RUN' if dry_run else 'APPLY'})")
    table.add_column("Skill")
    table.add_column("State")
    table.add_column("Action")
    table.add_column("Local→Remote")
    table.add_column("Reason")
    for i in plan.items:
        table.add_row(
            i.name,
            i.state,
            i.action,
            f"{(i.local_commit or '?')[:8]}→{(i.remote_commit or '?')[:8]}",
            i.reason,
        )
    console.print(table)
    if dry_run:
        console.print("[cyan]Dry-run only. Re-run with --apply to update.[/cyan]")
        return
    try:
        updated = apply_update(paths, plan, yes=yes, interactive=not yes)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Updated[/green] {len(updated)} skill(s): {', '.join(updated)}")


# ----- deploy -----


@app.command("deploy")
def deploy_cmd(
    target_or_skill: Optional[str] = typer.Argument(
        None,
        help="Target agent (cursor|claude|agents|codex) OR skill name when using --target",
    ),
    target: Optional[str] = typer.Option(
        None, "--target", help="Deploy destination agent"
    ),
    all_skills: bool = typer.Option(False, "--all", help="Deploy all enabled skills"),
    dry_run: bool = typer.Option(True, "--dry-run/--apply"),
    yes: bool = typer.Option(False, "--yes"),
    force: bool = typer.Option(False, "--force", help="Overwrite CONFLICT targets"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Copy-deploy skills to agents. Default dry-run. Never touches Codex .system."""
    paths = _paths()
    _refresh_registry()

    only: Optional[List[str]] = None
    targets: Optional[List[str]] = None
    known = {"cursor", "claude", "agents", "codex"}

    if target:
        targets = [target]
        if target_or_skill and target_or_skill not in known:
            only = [target_or_skill]
        elif not target_or_skill and not all_skills:
            only = None  # all enabled for that target
    elif target_or_skill in known:
        targets = [target_or_skill]
    elif target_or_skill:
        only = [target_or_skill]
        targets = None
    else:
        targets = None
        only = None

    plan = build_deploy_plan(
        paths, dry_run=dry_run, only=only, targets=targets, force=force
    )

    if json_out:
        console.print_json(
            data={
                "dry_run": dry_run,
                "blocked_targets": plan.blocked_targets,
                "actions": [
                    {
                        "agent": a.agent,
                        "skill": a.skill,
                        "action": a.action,
                        "src": a.src,
                        "dest": a.dest,
                        "reason": a.reason,
                    }
                    for a in plan.actions
                ],
            }
        )
        if dry_run:
            return

    console.print(f"[bold]jskill deploy ({'DRY-RUN' if dry_run else 'APPLY'})[/bold]")
    if plan.blocked_targets:
        console.print("[yellow]Blocked targets[/yellow]")
        for b in plan.blocked_targets:
            console.print(f"  - {b}")

    table = Table(title="Actions")
    table.add_column("Skill")
    table.add_column("Target")
    table.add_column("Action")
    table.add_column("Dest")
    table.add_column("Reason")
    shown = 0
    for a in plan.actions:
        if a.action in {"BLOCKED", "SKIP"} and shown > 12:
            continue
        table.add_row(a.skill, a.agent, a.action, a.dest, a.reason or "")
        shown += 1
        if shown > 80:
            break
    console.print(table)

    if dry_run:
        console.print("[cyan]Dry-run only. Re-run with --apply to copy.[/cyan]")
        return
    try:
        apply_deploy(paths, plan, yes=yes, interactive=not yes)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print("[green]Deploy apply complete.[/green]")


# ----- backup / restore -----


@app.command("backup")
def backup_cmd(
    output: Optional[Path] = typer.Option(None, "--output", "-o"),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    """Create a tar.gz backup of skills + registry + manifest + collections."""
    paths = _paths()
    try:
        out = create_backup(paths, output, yes=yes, interactive=not yes)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Backup written[/green] {out}")


@app.command("restore")
def restore_cmd(
    archive: Path = typer.Argument(...),
    dry_run: bool = typer.Option(True, "--dry-run/--apply"),
    yes: bool = typer.Option(False, "--yes"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Restore from a jskill backup archive (default dry-run)."""
    paths = _paths()
    try:
        plan = build_restore_plan(paths, archive, dry_run=dry_run)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    payload = {
        "dry_run": dry_run,
        "archive": plan.archive,
        "skill_count": plan.skill_count,
        "new": plan.new_skills,
        "changed": plan.changed_skills,
        "unchanged": plan.unchanged_skills,
        "conflicts": plan.conflicts,
        "errors": plan.errors,
    }
    if json_out:
        console.print_json(data=payload)
    else:
        console.print(f"[bold]jskill restore ({'DRY-RUN' if dry_run else 'APPLY'})[/bold]")
        console.print(f"Archive: {plan.archive}")
        console.print(f"Will restore: {plan.skill_count} skills")
        console.print(f"New: {len(plan.new_skills)}")
        console.print(f"Changed/Conflicts: {len(plan.conflicts)}")
        console.print(f"Unchanged: {len(plan.unchanged_skills)}")
        if plan.errors:
            for e in plan.errors:
                console.print(f"[red]{e}[/red]")

    if dry_run:
        console.print("[cyan]Dry-run only. Re-run with --apply to restore.[/cyan]")
        return
    try:
        apply_restore(paths, archive, plan, yes=yes, interactive=not yes)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print("[green]Restore complete.[/green]")


# ----- collections -----


@collection_app.command("list")
def collection_list_cmd(json_out: bool = typer.Option(False, "--json")) -> None:
    paths = _paths()
    cols = list_collections(paths)
    if json_out:
        console.print_json(data=cols)
        return
    if not cols:
        console.print("No collections yet.")
        return
    table = Table(title="Collections")
    table.add_column("Name")
    table.add_column("Skills", justify="right")
    table.add_column("Description")
    for name, entry in sorted(cols.items()):
        table.add_row(
            name,
            str(len(entry.get("skills") or [])),
            entry.get("description") or "",
        )
    console.print(table)


@collection_app.command("create")
def collection_create_cmd(
    name: str = typer.Argument(...),
    description: str = typer.Option("", "--description"),
) -> None:
    paths = _paths()
    try:
        entry = create_collection(paths, name, description=description)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Created collection[/green] {entry['name']}")


@collection_app.command("add")
def collection_add_cmd(
    collection: str = typer.Argument(...),
    skill: str = typer.Argument(...),
) -> None:
    paths = _paths()
    try:
        entry = add_to_collection(paths, collection, skill)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(
        f"[green]Added[/green] {skill} -> {collection} "
        f"({len(entry.get('skills') or [])} skills)"
    )


@collection_app.command("remove")
def collection_remove_cmd(
    collection: str = typer.Argument(...),
    skill: str = typer.Argument(...),
) -> None:
    paths = _paths()
    try:
        entry = remove_from_collection(paths, collection, skill)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[yellow]Removed[/yellow] {skill} from {collection}")


@collection_app.command("info")
def collection_info_cmd(
    name: str = typer.Argument(...),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    paths = _paths()
    try:
        entry = collection_info(paths, name)
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    if json_out:
        console.print_json(data=entry)
        return
    console.print(f"[bold]{entry['name']}[/bold]")
    console.print(f"  description: {entry.get('description')}")
    console.print(f"  skills: {', '.join(entry.get('skills') or [])}")


@collection_app.command("install")
def collection_install_cmd(
    name: str = typer.Argument(...),
    target: Optional[str] = typer.Option(None, "--target"),
    dry_run: bool = typer.Option(True, "--dry-run/--apply"),
    yes: bool = typer.Option(False, "--yes"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Deploy all skills in a collection (default dry-run)."""
    paths = _paths()
    targets = [target] if target else None
    try:
        result = install_collection(
            paths,
            name,
            targets=targets,
            dry_run=dry_run,
            yes=yes,
            interactive=not yes,
        )
    except SafetyError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    if json_out:
        console.print_json(data=result)
        return
    console.print(
        f"Collection install ({'DRY-RUN' if dry_run else 'APPLY'}): {name}"
    )
    console.print(f"Skills: {', '.join(result['skills'])}")
    if result.get("blocked_targets"):
        for b in result["blocked_targets"]:
            console.print(f"[yellow]blocked[/yellow] {b}")


if __name__ == "__main__":
    app()
