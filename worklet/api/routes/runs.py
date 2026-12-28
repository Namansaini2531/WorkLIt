"""Execution Run routes: scan, dry-run preview, NEEDS_INPUT resolution, risk-tiered approve, reject, audit, and hash-verified undo."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.audit import serialize_audit_event
from worklet.engine.sandbox import SandboxError
from worklet.engine.step_runner import StepRunner
from worklet.models.db_models import AuditEvent, ContextReport, ExecutionRun, RegisteredWorkspace, Workflow
from worklet.models.schemas import (
    ExecutionRunOut,
    RunApproveRequest,
    RunNeedsInputResolution,
    RunPreviewRequest,
    RunScanRequest,
)

router = APIRouter(prefix="/api/runs", tags=["Execution Runs"])


def _get_wf_and_ws(db: Session, workflow_id: str, workspace_id: str):
    wf = (
        db.query(Workflow)
        .filter((Workflow.id == workflow_id) | (Workflow.slug == workflow_id))
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    ws = db.get(RegisteredWorkspace, workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Registered workspace not found")
    return wf, ws


@router.post("/scan", response_model=ExecutionRunOut)
def scan_workspace(payload: RunScanRequest, db: Session = Depends(get_db)):
    wf, ws = _get_wf_and_ws(db, payload.workflow_id, payload.workspace_id)
    try:
        return StepRunner.scan_workspace(db, wf, ws)
    except (SandboxError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/preview", response_model=ExecutionRunOut)
def preview_run(payload: RunPreviewRequest, db: Session = Depends(get_db)):
    wf, ws = _get_wf_and_ws(db, payload.workflow_id, payload.workspace_id)
    existing_run = db.get(ExecutionRun, payload.run_id) if payload.run_id else None
    try:
        return StepRunner.generate_preview(
            db,
            wf,
            ws,
            run=existing_run,
            use_ai=payload.use_ai,
            dry_run=payload.dry_run,
            lang=payload.lang,
            inputs=payload.inputs,
            provider_override=payload.provider_override,
        )
    except (SandboxError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{run_id}/resolve-input", response_model=ExecutionRunOut)
def resolve_missing_input(
    run_id: str, payload: RunNeedsInputResolution, db: Session = Depends(get_db)
):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    try:
        return StepRunner.resolve_needs_input(
            db,
            run,
            action=payload.action,
            missing_item=payload.missing_item,
            located_relpath=payload.located_relpath,
            lang=payload.lang,
        )
    except (SandboxError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{run_id}/approve", response_model=ExecutionRunOut)
def approve_run(
    run_id: str,
    payload: RunApproveRequest | None = None,
    db: Session = Depends(get_db),
):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    try:
        items = (
            [it.model_dump() for it in payload.items]
            if payload and payload.items
            else None
        )
        return StepRunner.approve_and_execute(
            db,
            run,
            items=items,
            confirm_high_risk=payload.confirm_high_risk if payload else False,
            confirmation_text=payload.confirmation_text if payload else "",
        )
    except (SandboxError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{run_id}/reject", response_model=ExecutionRunOut)
def reject_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    try:
        return StepRunner.reject_run(db, run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{run_id}/audit")
def get_run_audit(
    run_id: str,
    lang: str = Query(default="en", pattern="^(en|hi)$"),
    db: Session = Depends(get_db),
):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.run_id == run_id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .all()
    )
    ctx_row = db.get(ContextReport, run.context_report_id) if run.context_report_id else None
    return {
        "run_id": run_id,
        "lang": lang,
        "blocked_count": sum(1 for e in events if e.blocked_code or e.status == "blocked"),
        "context_report": (
            {
                "layout_type": ctx_row.layout_type,
                "known_folders": ctx_row.known_folders_json,
                "installed_apps": ctx_row.installed_apps_json,
                "summary": ctx_row.summary_json,
            }
            if ctx_row
            else None
        ),
        "events": [serialize_audit_event(e, lang=lang) for e in events],
    }


@router.post("/{run_id}/undo")
def undo_run(
    run_id: str,
    force_remove_modified: bool = False,
    db: Session = Depends(get_db),
):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    try:
        res = StepRunner.undo_run(db, run, force_remove_modified=force_remove_modified)
        db.refresh(run)
        return {
            "undo": {
                "run_id": res.run_id,
                "success": res.success,
                "restored_count": res.restored_count,
                "failed_count": res.failed_count,
                "skipped_modified_count": res.skipped_modified_count,
                "modified_files": res.modified_files,
                "removed_folders": res.removed_folders,
                "errors": res.errors,
            },
            "run": ExecutionRunOut.model_validate(run).model_dump(),
        }
    except (SandboxError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("", response_model=list[ExecutionRunOut])
def list_runs(db: Session = Depends(get_db)):
    return db.query(ExecutionRun).order_by(ExecutionRun.created_at.desc()).limit(50).all()


@router.get("/{run_id}", response_model=ExecutionRunOut)
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    return run
