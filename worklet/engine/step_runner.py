"""Step Runner: orchestrates predefined workflow steps, context detection, NEEDS_INPUT, risk-tiered approvals, dry-run, and audit events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.ai_adapter import ModelAdapter
from worklet.engine.audit import emit_audit_event
from worklet.engine.context_detector import detect_context
from worklet.engine.executor import SafeExecutor
from worklet.engine.loader import WorkflowLoader
from worklet.engine.planner import WorkflowPlanner
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.scanner import WorkspaceScanner
from worklet.engine.undo_journal import UndoManager, UndoResult
from worklet.models.db_models import (
    ContextReport,
    ExecutionOperation,
    ExecutionRun,
    ExecutionStep,
    ModelConfiguration,
    ProfileSettings,
    RegisteredWorkspace,
    Workflow,
)


def _load_active_adapter(
    db: Session, *, provider_override: str | None = None
) -> tuple[ModelAdapter, bool]:
    cfg = db.get(ModelConfiguration, 1)
    if cfg is not None:
        provider = provider_override or cfg.provider
        return (
            ModelAdapter(
                provider=provider,
                model_name=None if provider_override else cfg.model_name,
                ollama_base_url=cfg.ollama_base_url,
                gemini_model=cfg.gemini_model,
                groq_model=cfg.groq_model,
                openai_compat_base_url=cfg.openai_compat_base_url,
                openai_compat_model=cfg.openai_compat_model,
                openai_compat_api_key_env=cfg.openai_compat_api_key_env,
                timeout_seconds=cfg.timeout_seconds,
            ),
            cfg.allow_fallback,
        )
    return ModelAdapter(provider=provider_override), True


class StepRunner:
    """Executes predefined workflow phases and maintains ExecutionRun/AuditEvent state."""

    @staticmethod
    def _ensure_runnable(workflow: Workflow) -> None:
        if workflow.is_quarantined:
            raise ValueError(
                f"Workflow '{workflow.name}' is quarantined: {workflow.quarantine_reason}"
            )
        if workflow.needs_consent:
            raise ValueError(
                f"Workflow '{workflow.name}' requires permission consent before running."
            )

    @staticmethod
    def scan_workspace(
        db: Session,
        workflow: Workflow,
        workspace: RegisteredWorkspace,
        *,
        lang: str = "en",
        chain_run_id: str | None = None,
    ) -> ExecutionRun:
        StepRunner._ensure_runnable(workflow)
        manifest = WorkflowLoader.validate_manifest_dict(workflow.manifest_json)
        sandbox = WorkspaceSandbox(workspace.path)
        settings = get_settings()

        ctx_data = detect_context(sandbox.root)
        ctx_row = ContextReport(
            workspace_path=ctx_data.workspace_path,
            layout_type=ctx_data.layout_type,
            known_folders_json=ctx_data.known_folders,
            candidate_workspaces_json=ctx_data.candidate_workspaces,
            installed_apps_json=ctx_data.installed_apps,
            summary_json=ctx_data.summary,
        )
        db.add(ctx_row)
        db.flush()

        run = ExecutionRun(
            workflow_id=workflow.id,
            workspace_id=workspace.id,
            status="scanned",
            language=lang,
            context_report_id=ctx_row.id,
            chain_run_id=chain_run_id,
        )
        db.add(run)
        db.flush()
        ctx_row.run_id = run.id

        emit_audit_event(
            db,
            run_id=run.id,
            chain_run_id=chain_run_id,
            step="detect_context",
            action="detect_context",
            status="ok",
            risk_tier="low",
            event_key="audit.context_detected",
            params={
                "count": ctx_data.summary.get("folders_found", 0),
                "layout": ctx_data.layout_type,
                "apps": ctx_data.summary.get("apps_detected", 0),
            },
        )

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
            or manifest.template_type in ("project_analyzer", "assignment_submission"),
        )
        scan_result = scanner.scan()

        # Emit first-class INJECTION_SUSPECTED blocked/warning audit events for flagged files
        for wf_msg in scan_result.security_warnings:
            source_hint = wf_msg.split("]", 1)[0].lstrip("[") if "[" in wf_msg else "document"
            emit_audit_event(
                db,
                run_id=run.id,
                chain_run_id=chain_run_id,
                step="scan_directory",
                action="inspect_document",
                status="blocked",
                risk_tier="high",
                event_key="audit.blocked_injection",
                params={"source": source_hint},
                blocked_code="INJECTION_SUSPECTED",
            )

        emit_audit_event(
            db,
            run_id=run.id,
            chain_run_id=chain_run_id,
            step="scan_directory",
            action="scan",
            status="ok",
            risk_tier="low",
            event_key="audit.scan_completed",
            params={"count": scan_result.total_scanned},
        )

        run.scan_summary = {
            "workspace_name": workspace.name,
            "layout_type": ctx_data.layout_type,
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
            "layout_type": ctx_data.layout_type,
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
        dry_run: bool = False,
        lang: str = "en",
        inputs: dict[str, Any] | None = None,
        provider_override: str | None = None,
        chain_run_id: str | None = None,
    ) -> ExecutionRun:
        StepRunner._ensure_runnable(workflow)
        manifest = WorkflowLoader.validate_manifest_dict(workflow.manifest_json)
        sandbox = WorkspaceSandbox(workspace.path)
        settings = get_settings()

        if run is None:
            run = StepRunner.scan_workspace(
                db, workflow, workspace, lang=lang, chain_run_id=chain_run_id
            )
        else:
            run.language = lang
            if chain_run_id:
                run.chain_run_id = chain_run_id

        # Clear prior preview ops if re-previewing
        db.query(ExecutionOperation).filter(ExecutionOperation.run_id == run.id).delete()

        ctx_row = db.get(ContextReport, run.context_report_id) if run.context_report_id else None
        ctx_dict = (
            {
                "layout_type": ctx_row.layout_type,
                "known_folders": ctx_row.known_folders_json,
                "installed_apps": ctx_row.installed_apps_json,
                "summary": ctx_row.summary_json,
            }
            if ctx_row
            else {}
        )

        scanner = WorkspaceScanner(
            sandbox,
            supported_extensions=manifest.input_schema.supported_extensions,
            max_file_size_mb=min(
                manifest.input_schema.max_file_size_mb, settings.worklet_max_file_size_mb
            ),
            max_files=min(manifest.input_schema.max_files, settings.worklet_max_files_per_scan),
            recursive=manifest.input_schema.recursive
            or manifest.template_type in ("project_analyzer", "assignment_submission"),
        )
        scan_result = scanner.scan()

        adapter, allow_fallback = _load_active_adapter(db, provider_override=provider_override)

        step_classify = ExecutionStep(
            run_id=run.id,
            step_order=2,
            step_type=(
                "find_candidates"
                if manifest.template_type == "assignment_submission"
                else "classify_documents"
                if manifest.template_type == "study_organizer"
                else "analyze_project"
            ),
            status="running",
        )
        db.add(step_classify)
        db.flush()

        merged_inputs = dict((run.plan_summary or {}).get("_inputs") or {})
        if inputs:
            merged_inputs.update(inputs)

        planned = WorkflowPlanner.build_plan(
            manifest,
            sandbox,
            scan_result,
            adapter,
            use_ai=use_ai,
            allow_fallback=allow_fallback,
            inputs=merged_inputs,
            context_report=ctx_dict,
        )

        step_classify.status = "completed"
        step_classify.finished_at = datetime.now(timezone.utc)
        step_classify.details = {
            "provider_used": planned.provider_used,
            "model_used": planned.model_used,
            "used_fallback": planned.used_fallback,
            "fallback_reason": planned.fallback_reason,
        }

        for bev in planned.blocked_events:
            emit_audit_event(
                db,
                run_id=run.id,
                chain_run_id=run.chain_run_id,
                step="validate_plan",
                action="validate",
                status="blocked",
                risk_tier="high",
                event_key=bev["event_key"],
                params=bev.get("params") or {},
                blocked_code=bev["code"],
            )

        # Log version warnings & candidate selections
        for req_name, vw_msg in (planned.summary.get("version_warnings") or {}).items():
            emit_audit_event(
                db,
                run_id=run.id,
                chain_run_id=run.chain_run_id,
                step="find_candidates",
                action="version_check",
                status="info",
                risk_tier="low",
                event_key="audit.version_conflict",
                params={"item": req_name, "filename": vw_msg},
            )

        run.model_provider_used = planned.provider_used
        run.model_name_used = planned.model_used
        run.used_fallback = planned.used_fallback
        run.fallback_reason = planned.fallback_reason
        run.is_dry_run = dry_run
        run.risk_summary = planned.risk_summary
        run.security_warnings = scan_result.security_warnings

        summary_with_inputs = dict(planned.summary)
        summary_with_inputs["_inputs"] = merged_inputs
        run.plan_summary = summary_with_inputs

        if planned.needs_input is not None:
            run.needs_input_json = planned.needs_input
            run.status = "needs_input"
            for miss in planned.needs_input.get("missing_items", []):
                emit_audit_event(
                    db,
                    run_id=run.id,
                    chain_run_id=run.chain_run_id,
                    step="check_completeness",
                    action="missing_item",
                    status="info",
                    risk_tier="low",
                    event_key="audit.missing_item",
                    params={"item": miss["item"]},
                )
            db.commit()
            db.refresh(run)
            return run

        run.needs_input_json = None
        db.add(
            ExecutionStep(
                run_id=run.id,
                step_order=3,
                step_type="validate_plan",
                status="completed",
                finished_at=datetime.now(timezone.utc),
                details=planned.risk_summary,
            )
        )

        # Persist exact plan objects shared between dry-run preview and execution
        for op in planned.operations:
            db.add(
                ExecutionOperation(
                    run_id=run.id,
                    op_type=op.op_type,
                    risk_tier=op.risk_tier,
                    approved=None,
                    high_risk_confirmed=False,
                    is_undoable=op.is_undoable,
                    version_flag=op.version_flag,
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

        run.status = "preview_ready"
        db.commit()
        db.refresh(run)
        return run

    @staticmethod
    def resolve_needs_input(
        db: Session,
        run: ExecutionRun,
        *,
        action: str,
        missing_item: str,
        located_relpath: str | None = None,
        lang: str = "en",
    ) -> ExecutionRun:
        if run.status != "needs_input":
            raise ValueError(f"Run '{run.id}' is not waiting for input (status: {run.status}).")
        if action == "stop":
            run.status = "rejected"
            run.needs_input_json = None
            db.commit()
            db.refresh(run)
            return run

        inputs = dict((run.plan_summary or {}).get("_inputs") or {})
        if action == "skip":
            skipped = list(inputs.get("skipped_items") or [])
            if missing_item not in skipped:
                skipped.append(missing_item)
            inputs["skipped_items"] = skipped
        elif action == "locate":
            if not located_relpath:
                raise ValueError("located_relpath is required when action='locate'.")
            located = dict(inputs.get("located_items") or {})
            located[missing_item] = located_relpath
            inputs["located_items"] = located

        return StepRunner.generate_preview(
            db,
            run.workflow,
            run.workspace,
            run=run,
            use_ai=not run.used_fallback,
            dry_run=run.is_dry_run,
            lang=lang,
            inputs=inputs,
            provider_override=run.model_provider_used
            if run.model_provider_used != "fallback"
            else None,
        )

    @staticmethod
    def approve_and_execute(
        db: Session,
        run: ExecutionRun,
        *,
        items: list[dict[str, Any]] | None = None,
        confirm_high_risk: bool = False,
        confirmation_text: str = "",
        simulate_failure_at_index: int | None = None,
    ) -> ExecutionRun:
        if run.status not in ("preview_ready", "approved"):
            raise ValueError(
                f"Run '{run.id}' cannot be approved from status '{run.status}'."
            )

        manifest = WorkflowLoader.validate_manifest_dict(run.workflow.manifest_json)
        if items:
            by_id = {it["operation_id"]: it for it in items}
            for op in run.operations:
                if op.id in by_id:
                    op.approved = bool(by_id[op.id].get("approved", True))
                    op.high_risk_confirmed = bool(by_id[op.id].get("high_risk_confirmed", False))

        profile_cfg = db.get(ProfileSettings, 1)
        allow_delete = bool(profile_cfg.allow_delete_to_trash) if profile_cfg else False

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
            allow_delete=allow_delete,
            confirm_high_risk=confirm_high_risk,
            confirmation_text=confirmation_text,
            simulate_failure_at_index=simulate_failure_at_index,
        )

        step_exec.finished_at = datetime.now(timezone.utc)
        step_exec.status = "completed" if summary.failed == 0 else "failed"
        step_exec.details = {
            "completed": summary.completed,
            "skipped": summary.skipped,
            "blocked": summary.blocked,
            "failed": summary.failed,
            "backups_created": summary.backups_created,
            "errors": summary.errors,
        }

        db.add(
            ExecutionStep(
                run_id=run.id,
                step_order=5,
                step_type="generate_report",
                status="completed",
                finished_at=datetime.now(timezone.utc),
                details={"summary": summary.__dict__},
            )
        )

        run.execution_report = {
            "completed": summary.completed,
            "skipped": summary.skipped,
            "blocked": summary.blocked,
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
        if run.status not in ("scanned", "preview_ready", "needs_input"):
            raise ValueError(f"Run '{run.id}' cannot be rejected from status '{run.status}'.")
        run.status = "rejected"
        for op in run.operations:
            op.execution_status = "skipped"
        db.commit()
        db.refresh(run)
        return run

    @staticmethod
    def undo_run(
        db: Session, run: ExecutionRun, *, force_remove_modified: bool = False
    ) -> UndoResult:
        if run.status not in ("completed", "failed"):
            raise ValueError(f"Run '{run.id}' cannot be undone from status '{run.status}'.")
        return UndoManager.undo_run(db, run, force_remove_modified=force_remove_modified)
