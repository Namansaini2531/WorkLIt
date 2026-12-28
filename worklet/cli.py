"""Worklet CLI (pipx-compatible) for managing, packaging, running, testing, and undoing workflows."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from worklet.database import init_db, session_scope
from worklet.engine.demo_setup import ensure_demo_datasets
from worklet.engine.packager import PackageSecurityError, WorkflowPackager
from worklet.engine.sandbox import SandboxError, WorkspaceSandbox
from worklet.engine.step_runner import StepRunner
from worklet.engine.templates import (
    build_manifest_from_create_request,
    seed_defaults,
    upsert_workflow_from_manifest,
)
from worklet.engine.trust_center import TrustCenterService
from worklet.models.db_models import ExecutionRun, RegisteredWorkspace, Workflow
from worklet.models.schemas import WorkflowCreateRequest

app = typer.Typer(
    name="worklet",
    help="Worklet — Intelligent Workflows, Made Portable.",
    no_args_is_help=True,
)
console = Console()


def _bootstrap() -> None:
    init_db()
    with session_scope() as db:
        seed_defaults(db)
        ensure_demo_datasets(db)


@app.command("list")
def list_workflows() -> None:
    """List installed workflows."""
    _bootstrap()
    with session_scope() as db:
        workflows = db.query(Workflow).order_by(Workflow.is_builtin.desc(), Workflow.name.asc()).all()
        table = Table(title="Installed Worklet Workflows")
        table.add_column("Slug", style="cyan")
        table.add_column("Name", style="bold")
        table.add_column("Version")
        table.add_column("Template")
        table.add_column("Status")
        for wf in workflows:
            status = "[red]QUARANTINED[/red]" if wf.is_quarantined else "[green]Ready[/green]"
            table.add_row(wf.slug, wf.name, wf.current_version, wf.template_type, status)
        console.print(table)


@app.command("create")
def create_workflow(
    slug: str = typer.Option(..., prompt=True, help="Unique workflow slug (lowercase, hyphens)"),
    name: str = typer.Option(..., prompt=True, help="Display name"),
    description: str = typer.Option("Custom Worklet workflow", prompt=True),
    template_type: str = typer.Option(
        "study_organizer", help="Template: study_organizer or project_analyzer"
    ),
    version: str = typer.Option("1.0.0", help="Semantic version"),
) -> None:
    """Create a reusable workflow from a built-in template."""
    _bootstrap()
    with session_scope() as db:
        if db.query(Workflow).filter(Workflow.slug == slug).first():
            console.print(f"[red]Workflow '{slug}' already exists.[/red]")
            raise typer.Exit(code=1)
        perms = (
            ["read_files", "write_files"]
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


@app.command("package")
def package_workflow(slug: str = typer.Argument(..., help="Workflow slug or ID")) -> None:
    """Export a workflow into a portable, SHA-256 checksummed ZIP package."""
    _bootstrap()
    with session_scope() as db:
        wf = db.query(Workflow).filter((Workflow.slug == slug) | (Workflow.id == slug)).first()
        if wf is None:
            console.print(f"[red]Workflow '{slug}' not found.[/red]")
            raise typer.Exit(code=1)
        pkg = WorkflowPackager.export_package(db, wf)
        console.print(f"[green]Packaged:[/green] {pkg.package_path}")
        console.print(f"[cyan]SHA-256:[/cyan]  {pkg.sha256_checksum}")


@app.command("install")
def install_package(
    source: str = typer.Argument(..., help="Path to local .zip package or HTTPS GitHub URL"),
    checksum: Optional[str] = typer.Option(None, "--checksum", help="Expected SHA-256 checksum"),
) -> None:
    """Install a portable workflow from a local ZIP archive or trusted GitHub URL."""
    _bootstrap()
    with session_scope() as db:
        try:
            if source.startswith("https://"):
                wf, pkg = WorkflowPackager.install_from_github(db, source)
            else:
                path = Path(source)
                if not path.exists():
                    console.print(f"[red]File not found:[/red] {source}")
                    raise typer.Exit(code=1)
                wf, pkg = WorkflowPackager.import_zip_bytes(
                    db, path.read_bytes(), path.name, expected_checksum=checksum
                )
            console.print(
                f"[green]Installed[/green] '{wf.name}' ({wf.slug} v{wf.current_version}) "
                f"[SHA-256: {pkg.sha256_checksum[:16]}...]"
            )
        except PackageSecurityError as exc:
            console.print(f"[red]Blocked & quarantined:[/red] {exc}")
            raise typer.Exit(code=1)


@app.command("run")
def run_workflow(
    slug: str = typer.Argument(..., help="Workflow slug or ID"),
    workspace: Optional[str] = typer.Option(
        None, "--workspace", "-w", help="Local workspace folder path (defaults to demo folder)"
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Approve proposed plan without interactive prompt"),
    no_ai: bool = typer.Option(False, "--no-ai", help="Force deterministic offline rule-based mode"),
) -> None:
    """Scan a workspace, preview proposed actions, and execute after approval."""
    _bootstrap()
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
            ws = (
                db.query(RegisteredWorkspace)
                .filter(RegisteredWorkspace.path == str(resolved))
                .first()
            )
            if ws is None:
                ws = RegisteredWorkspace(name=resolved.name, path=str(resolved), is_demo=False)
                db.add(ws)
                db.flush()
        else:
            demo_name = (
                "Demo: Sample Python Project"
                if wf.template_type == "project_analyzer"
                else "Demo: Messy Study Folder"
            )
            ws = db.query(RegisteredWorkspace).filter(RegisteredWorkspace.name == demo_name).first()
            if ws is None:
                console.print("[red]No workspace specified and demo workspace missing.[/red]")
                raise typer.Exit(code=1)

        run = StepRunner.generate_preview(db, wf, ws, use_ai=not no_ai)
        console.print(
            f"\n[bold]Preview for Run {run.id}[/bold] "
            f"(Provider: {run.model_provider_used} / {run.model_name_used}, fallback={run.used_fallback})"
        )
        if run.security_warnings:
            for warn in run.security_warnings:
                console.print(f"[yellow]Security Warning:[/yellow] {warn}")

        table = Table(title="Proposed Operations")
        table.add_column("Op")
        table.add_column("Source")
        table.add_column("Destination")
        table.add_column("Reason")
        table.add_column("Status")
        for op in run.operations:
            table.add_row(
                op.op_type,
                op.source_relpath or "-",
                op.destination_relpath,
                op.reason[:60],
                f"{op.permission_status}/{op.validation_status}",
            )
        console.print(table)

        if not run.operations:
            console.print("[yellow]No operations proposed.[/yellow]")
            return

        approved = yes or typer.confirm("Approve and execute these operations?", default=False)
        if not approved:
            StepRunner.reject_run(db, run)
            console.print("[yellow]Execution rejected by user. No files were modified.[/yellow]")
            return

        completed = StepRunner.approve_and_execute(db, run)
        console.print(
            f"[green]Run {completed.id} {completed.status}[/green]: "
            f"completed={completed.execution_report.get('completed', 0)}, "
            f"failed={completed.execution_report.get('failed', 0)}"
        )
        console.print(f"To undo this run: [cyan]worklet undo {completed.id}[/cyan]")


@app.command("test")
def test_workflow(slug: str = typer.Argument(..., help="Workflow slug or ID")) -> None:
    """Run live Trust Center security, sandbox, and undo verification tests."""
    _bootstrap()
    with session_scope() as db:
        wf = db.query(Workflow).filter((Workflow.slug == slug) | (Workflow.id == slug)).first()
        if wf is None:
            console.print(f"[red]Workflow '{slug}' not found.[/red]")
            raise typer.Exit(code=1)
        card = TrustCenterService.run_trust_suite(db, wf)
        table = Table(title=f"Trust Card: {card.workflow_name} (Score: {card.trust_score}%)")
        table.add_column("Test")
        table.add_column("Status")
        table.add_column("Details")
        for t in card.attack_tests:
            color = "green" if t.status == "passed" else "red"
            table.add_row(t.test_name, f"[{color}]{t.status.upper()}[/{color}]", t.details)
        table.add_row(
            "undo_verification",
            "[green]PASSED[/green]" if card.undo_verification["workspace_restored"] else "[red]FAILED[/red]",
            card.undo_verification["details"],
        )
        console.print(table)
        console.print(card.trust_score_explanation)


@app.command("history")
def history() -> None:
    """Show recent workflow execution runs."""
    _bootstrap()
    with session_scope() as db:
        runs = db.query(ExecutionRun).order_by(ExecutionRun.created_at.desc()).limit(20).all()
        table = Table(title="Execution History")
        table.add_column("Run ID", style="cyan")
        table.add_column("Workflow")
        table.add_column("Workspace")
        table.add_column("Status")
        table.add_column("Provider")
        for r in runs:
            table.add_row(
                r.id,
                r.workflow.slug if r.workflow else r.workflow_id,
                r.workspace.name if r.workspace else r.workspace_id,
                r.status,
                r.model_provider_used,
            )
        console.print(table)


@app.command("undo")
def undo_run(run_id: str = typer.Argument(..., help="Execution Run ID")) -> None:
    """Safely undo a completed workflow run."""
    _bootstrap()
    with session_scope() as db:
        run = db.get(ExecutionRun, run_id)
        if run is None:
            console.print(f"[red]Run '{run_id}' not found.[/red]")
            raise typer.Exit(code=1)
        res = StepRunner.undo_run(db, run)
        if res.success:
            console.print(
                f"[green]Undone run {run_id}:[/green] restored {res.restored_count} items, "
                f"removed {len(res.removed_folders)} empty folders."
            )
        else:
            console.print(f"[red]Undo encountered errors:[/red] {res.errors}")
            raise typer.Exit(code=1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
