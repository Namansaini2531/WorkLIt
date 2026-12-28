"""Step Runner: orchestrates predefined workflow steps without executing arbitrary code."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.ai_adapter import ModelAdapter
from worklet.engine.executor import SafeExecutor
from worklet.engine.loader import WorkflowLoader
from worklet.engine.planner import WorkflowPlanner
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.scanner import WorkspaceScanner
from worklet.engine.undo_journal import UndoManager, UndoResult
from worklet.models.db_models import (
    ExecutionOperation,
    ExecutionRun,
    ExecutionStep,
    ModelConfiguration,
    RegisteredWorkspace,
    Workflow,
)


def _load_active_adapter(db: Session) -> tuple[ModelAdapter, bool]:
    cfg = db.get(ModelConfiguration, 1)
    if cfg is not None:
        return (
            ModelAdapter(
                provider=cfg.provider,
                model_name=cfg.model_name,
                ollama_base_url=cfg.ollama_base_url,
                gemini_model=cfg.gemini_model,
                groq_model=cfg.groq_model,
                timeout_seconds=cfg.timeout_seconds,
            ),
            cfg.allow_fallback,
        )
    return ModelAdapter(), True


class StepRunner:
    """Executes predefined workflow phases and maintains ExecutionRun/ExecutionStep state."""

    @staticmethod
    def scan_workspace(
        db: Session, workflow: Workflow, workspace: RegisteredWorkspace
    ) -> ExecutionRun:
        if workflow.is_quarantined:
            raise ValueError(
                f"Workflow '{workflow.name}' is quarantined: {workflow.quarantine_reason}"
            )

        manifest = WorkflowLoader.validate_manifest_dict(workflow.manifest_json)
        sandbox = WorkspaceSandbox(workspace.path)
        settings = get_settings()

        run = ExecutionRun(
            workflow_id=workflow.id,
            workspace_id=workspace.id,
            status="scanned",
        )
        db.add(run)
        db.flush()

        step = ExecutionStep(
            run_id=run.id,
            step_order=1,
            step_type="scan_directory",
            status="running",
        )
        db.add(step)
        db.flush()

        scanner = WorkspaceScanner(
            sandbox,
            supported_extensions=manifest.input_schema.supported_extensions,
            max_file_size_mb=min(
                manifest.input_schema.max_file_size_mb, settings.worklet_max_file_size_mb
            ),
            max_files=min(manifest.input_schema.max_files, settings.worklet_max_files_per_scan),
            recursive=manifest.input_schema.recursive
            or manifest.template_type == "project_analyzer",
        )
        scan_result = scanner.scan()

        run.scan_summary = {
            "workspace_name": workspace.name,
            "total_scanned": scan_result.total_scanned,
            "skipped_count": len(scan_result.skipped_files),
            "skipped_files": scan_result.skipped_files,
            "directory_tree": scan_result.directory_tree,
            "files": [
                {
                    "filename": f.filename,
                    "relpath": f.relpath,
                    "extension": f.extension,
                    "size_bytes": f.size_bytes,
                    "kind": f.kind,
                    "excerpt": f.extracted_text[:400],
                    "security_flags": f.security_flags,
                    "extraction_error": f.extraction_error,
                }
                for f in scan_result.files
            ],
        }
        run.security_warnings = scan_result.security_warnings

        step.status = "completed"
        step.finished_at = datetime.now(timezone.utc)
        step.details = {
            "total_scanned": scan_result.total_scanned,
            "security_warnings": len(scan_result.security_warnings),
        }

        db.commit()
        db.refresh(run)
        return run

    @staticmethod
    def generate_preview(
        db: Session,
        workflow: Workflow,
        workspace: RegisteredWorkspace,
        *,
        run: ExecutionRun | None = None,
        use_ai: bool = True,
    ) -> ExecutionRun:
        if workflow.is_quarantined:
            raise ValueError(
                f"Workflow '{workflow.name}' is quarantined: {workflow.quarantine_reason}"
            )

        manifest = WorkflowLoader.validate_manifest_dict(workflow.manifest_json)
        sandbox = WorkspaceSandbox(workspace.path)
        settings = get_settings()

        if run is None:
            run = StepRunner.scan_workspace(db, workflow, workspace)

        # Clear prior preview ops if re-previewing
        db.query(ExecutionOperation).filter(ExecutionOperation.run_id == run.id).delete()

        scanner = WorkspaceScanner(
            sandbox,
            supported_extensions=manifest.input_schema.supported_extensions,
            max_file_size_mb=min(
                manifest.input_schema.max_file_size_mb, settings.worklet_max_file_size_mb
            ),
            max_files=min(manifest.input_schema.max_files, settings.worklet_max_files_per_scan),
            recursive=manifest.input_schema.recursive
            or manifest.template_type == "project_analyzer",
        )
        scan_result = scanner.scan()

        adapter, allow_fallback = _load_active_adapter(db)

        step_classify = ExecutionStep(
            run_id=run.id,
            step_order=2,
            step_type="classify_documents"
            if manifest.template_type == "study_organizer"
            else "analyze_project",
            status="running",
        )
        db.add(step_classify)
        db.flush()

        planned = WorkflowPlanner.build_plan(
            manifest,
            sandbox,
            scan_result,
            adapter,
            use_ai=use_ai,
            allow_fallback=allow_fallback,
        )

        step_classify.status = "completed"
        step_classify.finished_at = datetime.now(timezone.utc)
        step_classify.details = {
            "provider_used": planned.provider_used,
            "model_used": planned.model_used,
            "used_fallback": planned.used_fallback,
            "fallback_reason": planned.fallback_reason,
        }

        step_validate = ExecutionStep(
            run_id=run.id,
            step_order=3,
            step_type="validate_plan",
            status="completed",
            finished_at=datetime.now(timezone.utc),
            details=planned.summary,
        )
        db.add(step_validate)

        for op in planned.operations:
            db.add(
                ExecutionOperation(
                    run_id=run.id,
                    op_type=op.op_type,
                    source_relpath=op.source_relpath,
                    destination_relpath=op.destination_relpath,
                    category=op.category,
                    reason=op.reason,
                    permission_status=op.permission_status,
                    validation_status=op.validation_status,
                    validation_message=op.validation_message,
                    execution_status="pending",
                    file_content=op.file_content,
                    collision_resolved=op.collision_resolved,
                )
            )

        run.model_provider_used = planned.provider_used
        run.model_name_used = planned.model_used
        run.used_fallback = planned.used_fallback
        run.fallback_reason = planned.fallback_reason
        run.plan_summary = planned.summary
        run.security_warnings = scan_result.security_warnings
        run.status = "preview_ready"

        db.commit()
        db.refresh(run)
        return run

    @staticmethod
    def approve_and_execute(
        db: Session,
        run: ExecutionRun,
        *,
        simulate_failure_at_index: int | None = None,
    ) -> ExecutionRun:
        if run.status not in ("preview_ready", "approved"):
            raise ValueError(
                f"Run '{run.id}' cannot be approved from status '{run.status}'."
            )

        manifest = WorkflowLoader.validate_manifest_dict(run.workflow.manifest_json)
        run.status = "executing"
        run.approved_at = datetime.now(timezone.utc)
        db.flush()

        step_exec = ExecutionStep(
            run_id=run.id,
            step_order=4,
            step_type="execute_operations",
            status="running",
        )
        db.add(step_exec)
        db.flush()

        summary = SafeExecutor.execute_operations(
            db,
            run,
            manifest.permissions,
            allow_delete=False,
            simulate_failure_at_index=simulate_failure_at_index,
        )

        step_exec.finished_at = datetime.now(timezone.utc)
        step_exec.status = "completed" if summary.failed == 0 else "failed"
        step_exec.details = {
            "completed": summary.completed,
            "skipped": summary.skipped,
            "failed": summary.failed,
            "backups_created": summary.backups_created,
            "errors": summary.errors,
        }

        step_report = ExecutionStep(
            run_id=run.id,
            step_order=5,
            step_type="generate_report",
            status="completed",
            finished_at=datetime.now(timezone.utc),
            details={"summary": summary.__dict__},
        )
        db.add(step_report)

        run.execution_report = {
            "completed": summary.completed,
            "skipped": summary.skipped,
            "failed": summary.failed,
            "backups_created": summary.backups_created,
            "errors": summary.errors,
            "reversible": summary.completed > 0,
        }
        run.status = "completed" if summary.failed == 0 else "failed"
        if summary.errors:
            run.error_message = "; ".join(summary.errors)
        run.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(run)
        return run

    @staticmethod
    def reject_run(db: Session, run: ExecutionRun) -> ExecutionRun:
        if run.status not in ("scanned", "preview_ready"):
            raise ValueError(f"Run '{run.id}' cannot be rejected from status '{run.status}'.")
        run.status = "rejected"
        for op in run.operations:
            op.execution_status = "skipped"
        db.commit()
        db.refresh(run)
        return run

    @staticmethod
    def undo_run(db: Session, run: ExecutionRun) -> UndoResult:
        if run.status not in ("completed", "failed"):
            raise ValueError(f"Run '{run.id}' cannot be undone from status '{run.status}'.")
        return UndoManager.undo_run(db, run)
