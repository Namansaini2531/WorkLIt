"""Worklet CLI (pipx-compatible): profiles, pack/install .worklet with consent, context, bilingual dry-run, chain run, test, history, undo."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from worklet.config import set_active_profile
from worklet.database import init_db, reset_engine, session_scope
from worklet.engine.audit import serialize_audit_event
from worklet.engine.chainer import ChainRunner
from worklet.engine.context_detector import detect_context
from worklet.engine.demo_setup import ensure_demo_datasets
from worklet.engine.i18n import t
from worklet.engine.packager import (
    PackageSecurityError,
    WorkflowPackager,
    build_permission_prompt_payload,
)
from worklet.engine.sandbox import SandboxError, WorkspaceSandbox
from worklet.engine.step_runner import StepRunner
from worklet.engine.templates import (
    build_manifest_from_create_request,
    seed_defaults,
    upsert_workflow_from_manifest,
)
from worklet.engine.trust_center import TrustCenterService
from worklet.models.db_models import (
    AuditEvent,
    ChainRun,
    ExecutionRun,
    RegisteredWorkspace,
    Workflow,
    WorkflowChain,
)
from worklet.models.schemas import WorkflowCreateRequest

app = typer.Typer(
    name="worklet",
    help="Worklet — Secure, portable, reversible AI-assisted workflows.",
    no_args_is_help=True,
)
chain_app = typer.Typer(name="chain", help="Manage and run chained workflows.")
app.add_typer(chain_app)
console = Console()


def _bootstrap(profile: str | None = None) -> None:
    if profile:
        set_active_profile(profile)
        reset_engine()
    init_db()
    with session_scope() as db:
        seed_defaults(db)
        ensure_demo_datasets(db)


@app.command("list")
def list_workflows(profile: Optional[str] = typer.Option(None, "--profile", help="Profile name")) -> None:
    """List installed workflows in the active profile."""
    _bootstrap(profile)
    with session_scope() as db:
        workflows = db.query(Workflow).order_by(Workflow.is_builtin.desc(), Workflow.name.asc()).all()
        table = Table(title=f"Installed Workflows (profile: {profile or 'default'})")
        table.add_column("Slug", style="cyan")
        table.add_column("Name", style="bold")
        table.add_column("Version")
        table.add_column("Status")
        for wf in workflows:
            if wf.is_quarantined:
                status = "[red]QUARANTINED[/red]"
            elif wf.needs_consent:
                status = "[yellow]NEEDS CONSENT[/yellow]"
            else:
                status = "[green]Ready[/green]"
            table.add_row(wf.slug, wf.name, wf.current_version, status)
        console.print(table)


@app.command("context")
def context_cmd(
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w"),
) -> None:
    """Detect Windows Known Folders, folder layout, and installed apps (read-only)."""
    report = detect_context(workspace)
    console.print(f"[bold]Layout:[/bold] {report.layout_type}")
    for k, v in report.known_folders.items():
        console.print(f"  Folder {k}: {v['path']} (exists={v['exists']}, onedrive={v['onedrive_redirected']})")
    for k, v in report.installed_apps.items():
        console.print(f"  App {k}: detected={v['detected']} ({v['source']})")


@app.command("create")
def create_workflow(
    slug: str = typer.Option(..., prompt=True),
    name: str = typer.Option(..., prompt=True),
    description: str = typer.Option("Custom Worklet workflow", prompt=True),
    template_type: str = typer.Option("assignment_submission"),
    version: str = typer.Option("1.0.0"),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Create a reusable workflow from a built-in template."""
    _bootstrap(profile)
    with session_scope() as db:
        if db.query(Workflow).filter(Workflow.slug == slug).first():
            console.print(f"[red]Workflow '{slug}' already exists.[/red]")
            raise typer.Exit(code=1)
        perms = (
            ["read_files", "create_folders", "copy_files", "write_files", "open_external"]
            if template_type == "assignment_submission"
            else ["read_files", "write_files"]
            if template_type == "project_analyzer"
            else ["read_files", "create_folders", "move_files"]
        )
        req = WorkflowCreateRequest(
            slug=slug,
            name=name,
            description=description,
            version=version,
            template_type=template_type,
            permissions=perms,
        )
        manifest = build_manifest_from_create_request(req)
        wf = upsert_workflow_from_manifest(db, manifest, is_builtin=False)
        console.print(f"[green]Created workflow[/green] '{wf.name}' ({wf.slug} v{wf.current_version})")


@app.command("pack")
def pack_folder(
    folder: str = typer.Argument(..., help="Workflow folder containing workflow.json"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Output directory"),
) -> None:
    """Pack a workflow folder into a single hardened .worklet archive (no executable scripts)."""
    try:
        out_dir = Path(output) if output else None
        pkg_path, sha = WorkflowPackager.pack_folder(Path(folder), output_dir=out_dir)
        console.print(f"[green]Packed:[/green]  {pkg_path}")
        console.print(f"[cyan]SHA-256:[/cyan] {sha}")
    except PackageSecurityError as exc:
        console.print(f"[red]Pack failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("package")
def package_workflow(
    slug: str = typer.Argument(...),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Export an installed workflow into a single-file .worklet package."""
    _bootstrap(profile)
    with session_scope() as db:
        wf = db.query(Workflow).filter((Workflow.slug == slug) | (Workflow.id == slug)).first()
        if wf is None:
            console.print(f"[red]Workflow '{slug}' not found.[/red]")
            raise typer.Exit(code=1)
        pkg = WorkflowPackager.export_package(db, wf)
        console.print(f"[green]Exported:[/green] {pkg.package_path}")
        console.print(f"[cyan]SHA-256:[/cyan]  {pkg.sha256_checksum}")


@app.command("install")
def install_package(
    source: str = typer.Argument(..., help="Path to .worklet archive or HTTPS GitHub release .worklet URL"),
    checksum: Optional[str] = typer.Option(None, "--checksum"),
    accept_permissions: bool = typer.Option(
        False,
        "--accept-permissions",
        help="Non-interactive permission consent (prints warning).",
    ),
    lang: str = typer.Option("en", "--lang", help="Language: en or hi"),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Install a .worklet package with checksum verification and permission consent prompt."""
    _bootstrap(profile)
    with session_scope() as db:
        try:
            if source.startswith("https://"):
                wf, pkg = WorkflowPackager.install_from_github(
                    db, source, expected_checksum=checksum, auto_accept_permissions=False
                )
            else:
                path = Path(source)
                if not path.exists():
                    console.print(f"[red]File not found:[/red] {source}")
                    raise typer.Exit(code=1)
                wf, pkg = WorkflowPackager.import_zip_bytes(
                    db,
                    path.read_bytes(),
                    path.name,
                    expected_checksum=checksum,
                    auto_accept_permissions=False,
                )

            prompt_data = build_permission_prompt_payload(wf, pkg, lang=lang)
            console.print(f"\n[bold]{t('consent.title', lang)}: {wf.name} v{wf.current_version}[/bold]")
            console.print(f"{t('consent.checksum', lang)}: [cyan]{pkg.sha256_checksum}[/cyan]")
            for p in prompt_data["permissions"]:
                console.print(f"  - [{p['risk_level'].upper()}] {p['permission']}: {p['description']}")

            if wf.needs_consent:
                if accept_permissions:
                    console.print(
                        "[yellow]WARNING: --accept-permissions used. Granting declared permissions non-interactively.[/yellow]"
                    )
                    WorkflowPackager.record_consent(db, wf, pkg, accept=True, source="flag")
                else:
                    ok = typer.confirm(t("consent.accept", lang) + "?", default=False)
                    WorkflowPackager.record_consent(db, wf, pkg, accept=ok, source="cli")
                    if not ok:
                        console.print("[yellow]Declined. Workflow installed but disabled until consent is given.[/yellow]")
                        return

            console.print(f"[green]Installed & enabled[/green] '{wf.name}' ({wf.slug} v{wf.current_version})")
        except PackageSecurityError as exc:
            console.print(f"[red]Blocked & quarantined:[/red] {exc}")
            raise typer.Exit(code=1)


@app.command("run")
def run_workflow(
    slug: str = typer.Argument(...),
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview plan and plain-language log without modifying files"),
    yes: bool = typer.Option(False, "--yes", "-y"),
    no_ai: bool = typer.Option(False, "--no-ai"),
    lang: str = typer.Option("en", "--lang", help="Output language: en or hi"),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Detect context, preview risk-tiered plan, approve, execute, and print plain-language audit log."""
    _bootstrap(profile)
    with session_scope() as db:
        wf = db.query(Workflow).filter((Workflow.slug == slug) | (Workflow.id == slug)).first()
        if wf is None:
            console.print(f"[red]Workflow '{slug}' not found.[/red]")
            raise typer.Exit(code=1)

        if workspace:
            try:
                resolved = WorkspaceSandbox.validate_registration_path(workspace)
            except SandboxError as exc:
                console.print(f"[red]Sandbox rejected workspace:[/red] {exc}")
                raise typer.Exit(code=1)
            ws = db.query(RegisteredWorkspace).filter(RegisteredWorkspace.path == str(resolved)).first()
            if ws is None:
                ws = RegisteredWorkspace(name=resolved.name, path=str(resolved), is_demo=False)
                db.add(ws)
                db.flush()
        else:
            ws = db.query(RegisteredWorkspace).first()
            if ws is None:
                console.print("[red]No workspace registered.[/red]")
                raise typer.Exit(code=1)

        run = StepRunner.generate_preview(
            db, wf, ws, use_ai=not no_ai, dry_run=dry_run, lang=lang
        )
        console.print(f"\n[bold]Run {run.id}[/bold] (status={run.status}, provider={run.model_provider_used})")

        if run.status == "needs_input":
            console.print(f"[yellow]{t('status.needs_input', lang)}[/yellow]: {run.needs_input_json}")
            return

        table = Table(title="Execution Plan")
        table.add_column("Risk")
        table.add_column("Op")
        table.add_column("Source")
        table.add_column("Destination")
        table.add_column("Status")
        for op in run.operations:
            table.add_row(
                op.risk_tier,
                op.op_type,
                op.source_relpath or "-",
                op.destination_relpath,
                f"{op.permission_status}/{op.validation_status}",
            )
        console.print(table)

        if dry_run:
            console.print("[cyan]Dry-run complete. No files were modified.[/cyan]")
        else:
            approved = yes or typer.confirm("Approve and execute?", default=False)
            if not approved:
                StepRunner.reject_run(db, run)
                console.print("[yellow]Rejected. No files modified.[/yellow]")
                return
            run = StepRunner.approve_and_execute(db, run)
            console.print(f"[green]Run {run.id} {run.status}[/green]: {run.execution_report}")
            console.print(f"Undo: [cyan]worklet undo {run.id}[/cyan]")

        events = db.query(AuditEvent).filter(AuditEvent.run_id == run.id).all()
        console.print(f"\n[bold]{t('audit.title', lang)}[/bold]")
        for ev in events:
            data = serialize_audit_event(ev, lang=lang)
            tag = "[red]BLOCKED[/red] " if data["is_blocked"] else ""
            console.print(f"  {tag}{data['message']}")


@chain_app.command("run")
def chain_run_cmd(
    chain_slug: str = typer.Argument("organize-then-submit"),
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w"),
    yes: bool = typer.Option(False, "--yes", "-y"),
    no_ai: bool = typer.Option(False, "--no-ai"),
    lang: str = typer.Option("en", "--lang"),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Run a chained workflow sequence with per-stage approval."""
    _bootstrap(profile)
    with session_scope() as db:
        chain = db.query(WorkflowChain).filter(WorkflowChain.slug == chain_slug).first()
        if chain is None:
            console.print(f"[red]Chain '{chain_slug}' not found.[/red]")
            raise typer.Exit(code=1)
        if workspace:
            resolved = WorkspaceSandbox.validate_registration_path(workspace)
            ws = db.query(RegisteredWorkspace).filter(RegisteredWorkspace.path == str(resolved)).first()
            if ws is None:
                ws = RegisteredWorkspace(name=resolved.name, path=str(resolved), is_demo=False)
                db.add(ws)
                db.flush()
        else:
            ws = db.query(RegisteredWorkspace).first()
        cr, cur_run = ChainRunner.start_chain(db, chain, ws, use_ai=not no_ai, lang=lang)
        console.print(f"ChainRun [cyan]{cr.id}[/cyan] started at stage 1 ({cur_run.workflow.slug})")
        while True:
            approved = yes or typer.confirm(
                f"Approve stage {cr.current_stage + 1} ({cur_run.workflow.slug})?",
                default=False,
            )
            res = ChainRunner.advance_chain_stage(
                db, cr, approve_current=approved, use_ai=not no_ai, lang=lang
            )
            if res["done"]:
                console.print(f"[green]ChainRun {cr.id} status: {res['chain_run'].status}[/green]")
                break
            cr = res["chain_run"]
            cur_run = res["current_run"]


@app.command("test")
def test_workflow(
    slug: str = typer.Argument(...),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Run declarative tests/cases.json and live Trust Center security suite."""
    _bootstrap(profile)
    with session_scope() as db:
        wf = db.query(Workflow).filter((Workflow.slug == slug) | (Workflow.id == slug)).first()
        if wf is None:
            console.print(f"[red]Workflow '{slug}' not found.[/red]")
            raise typer.Exit(code=1)
        decl = WorkflowPackager.run_declarative_cases(wf)
        console.print(f"Declarative cases: [cyan]{decl['passed']}/{decl['total']}[/cyan] passed")
        card = TrustCenterService.run_trust_suite(db, wf)
        console.print(
            f"Trust Suite: [green]{card.summary['passed']}/{card.summary['total']}[/green] "
            f"(score: {card.trust_score}%)"
        )


@app.command("history")
def history(profile: Optional[str] = typer.Option(None, "--profile")) -> None:
    """Show recent execution runs."""
    _bootstrap(profile)
    with session_scope() as db:
        runs = db.query(ExecutionRun).order_by(ExecutionRun.created_at.desc()).limit(20).all()
        table = Table(title="Execution History")
        table.add_column("Run ID", style="cyan")
        table.add_column("Workflow")
        table.add_column("Status")
        table.add_column("Provider")
        table.add_column("Blocked")
        for r in runs:
            table.add_row(
                r.id,
                r.workflow.slug if r.workflow else r.workflow_id,
                r.status,
                r.model_provider_used,
                str(r.blocked_events_count or 0),
            )
        console.print(table)


@app.command("undo")
def undo_run(
    run_id: str = typer.Argument(...),
    profile: Optional[str] = typer.Option(None, "--profile"),
) -> None:
    """Undo a completed run (hash-verified)."""
    _bootstrap(profile)
    with session_scope() as db:
        run = db.get(ExecutionRun, run_id)
        if run is None:
            cr = db.get(ChainRun, run_id)
            if cr is not None:
                res = ChainRunner.undo_chain(db, cr)
                console.print(f"[green]Undone chain {run_id}:[/green] {res}")
                return
            console.print(f"[red]Run '{run_id}' not found.[/red]")
            raise typer.Exit(code=1)
        res = StepRunner.undo_run(db, run)
        if res.success:
            console.print(
                f"[green]Undone {run_id}:[/green] restored={res.restored_count}, skipped_modified={res.skipped_modified_count}"
            )
        else:
            console.print(f"[red]Undo errors:[/red] {res.errors}")
            raise typer.Exit(code=1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
