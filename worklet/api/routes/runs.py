"""Execution Run routes: scan, preview, approve, reject, inspect, and undo."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.sandbox import SandboxError
from worklet.engine.step_runner import StepRunner
from worklet.models.db_models import ExecutionRun, RegisteredWorkspace, Workflow
from worklet.models.schemas import ExecutionRunOut, RunPreviewRequest, RunScanRequest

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
            db, wf, ws, run=existing_run, use_ai=payload.use_ai
        )
    except (SandboxError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{run_id}/approve", response_model=ExecutionRunOut)
def approve_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    try:
        return StepRunner.approve_and_execute(db, run)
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


@router.post("/{run_id}/undo")
def undo_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(ExecutionRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    try:
        res = StepRunner.undo_run(db, run)
        db.refresh(run)
        return {
            "undo": {
                "run_id": res.run_id,
                "success": res.success,
                "restored_count": res.restored_count,
                "failed_count": res.failed_count,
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
