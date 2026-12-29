"""Read-only Context Detection API route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.context_detector import detect_context
from worklet.models.db_models import ContextReport, RegisteredWorkspace
from worklet.models.schemas import ContextDetectRequest

router = APIRouter(prefix="/api/context", tags=["Context"])


@router.post("/detect")
def detect_environment_context(
    payload: ContextDetectRequest, db: Session = Depends(get_db)
):
    target_path = None
    if payload.workspace_id:
        ws = db.get(RegisteredWorkspace, payload.workspace_id)
        if ws is None:
            raise HTTPException(status_code=404, detail="Registered workspace not found")
        target_path = ws.path
    elif payload.workspace_path:
        target_path = payload.workspace_path

    data = detect_context(target_path)
    row = ContextReport(
        workspace_path=data.workspace_path,
        layout_type=data.layout_type,
        known_folders_json=data.known_folders,
        candidate_workspaces_json=data.candidate_workspaces,
        installed_apps_json=data.installed_apps,
        summary_json=data.summary,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    out = data.to_dict()
    out["id"] = row.id
    return out
