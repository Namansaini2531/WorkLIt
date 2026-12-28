"""Registered workspace management routes (safe alternative to arbitrary path exposure)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.demo_setup import ensure_demo_datasets
from worklet.engine.sandbox import SandboxError, WorkspaceSandbox
from worklet.models.db_models import RegisteredWorkspace
from worklet.models.schemas import WorkspaceCreate, WorkspaceOut

router = APIRouter(prefix="/api/workspaces", tags=["Workspaces"])


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(db: Session = Depends(get_db)):
    return db.query(RegisteredWorkspace).order_by(RegisteredWorkspace.created_at.asc()).all()


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def register_workspace(payload: WorkspaceCreate, db: Session = Depends(get_db)):
    try:
        resolved = WorkspaceSandbox.validate_registration_path(payload.path)
    except SandboxError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    existing = (
        db.query(RegisteredWorkspace)
        .filter(RegisteredWorkspace.path == str(resolved))
        .first()
    )
    if existing is not None:
        return existing

    ws = RegisteredWorkspace(name=payload.name.strip(), path=str(resolved), is_demo=False)
    db.add(ws)
    db.commit()
    db.refresh(ws)
    return ws


@router.post("/demo-reset")
def reset_demo_workspaces(db: Session = Depends(get_db)):
    res = ensure_demo_datasets(db, reset_study_folder=True)
    return {
        "reset": True,
        "study_workspace_id": res["study"].id,
        "project_workspace_id": res["project"].id,
    }


@router.delete("/{workspace_id}")
def unregister_workspace(workspace_id: str, db: Session = Depends(get_db)):
    ws = db.get(RegisteredWorkspace, workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if ws.is_demo:
        raise HTTPException(
            status_code=400, detail="Built-in demo workspaces cannot be deleted."
        )
    db.delete(ws)
    db.commit()
    return {"deleted": True, "workspace_id": workspace_id}
