"""Workflow CRUD and Template routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.loader import WorkflowLoader
from worklet.engine.templates import (
    build_manifest_from_create_request,
    get_template_catalog,
    upsert_workflow_from_manifest,
)
from worklet.models.db_models import ExecutionRun, Workflow, WorkflowPackage, WorkflowVersion
from worklet.models.schemas import WorkflowCreateRequest, WorkflowOut, WorkflowUpdateRequest

router = APIRouter(prefix="/api/workflows", tags=["Workflows"])


@router.get("", response_model=list[WorkflowOut])
def list_workflows(db: Session = Depends(get_db)):
    return db.query(Workflow).order_by(Workflow.is_builtin.desc(), Workflow.created_at.desc()).all()


@router.get("/templates")
def list_templates():
    return get_template_catalog()


@router.post("", response_model=WorkflowOut, status_code=status.HTTP_201_CREATED)
def create_workflow(payload: WorkflowCreateRequest, db: Session = Depends(get_db)):
    if db.query(Workflow).filter(Workflow.slug == payload.slug).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Workflow with slug '{payload.slug}' already exists.",
        )
    try:
        manifest_dict = build_manifest_from_create_request(payload)
        wf = upsert_workflow_from_manifest(db, manifest_dict, is_builtin=False)
        db.commit()
        db.refresh(wf)
        return wf
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/{workflow_id}")
def get_workflow(workflow_id: str, db: Session = Depends(get_db)):
    wf = (
        db.query(Workflow)
        .filter((Workflow.id == workflow_id) | (Workflow.slug == workflow_id))
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    versions = (
        db.query(WorkflowVersion)
        .filter(WorkflowVersion.workflow_id == wf.id)
        .order_by(WorkflowVersion.created_at.desc())
        .all()
    )
    packages = (
        db.query(WorkflowPackage)
        .filter(WorkflowPackage.workflow_id == wf.id)
        .order_by(WorkflowPackage.created_at.desc())
        .all()
    )
    runs = (
        db.query(ExecutionRun)
        .filter(ExecutionRun.workflow_id == wf.id)
        .order_by(ExecutionRun.created_at.desc())
        .limit(10)
        .all()
    )
    out = WorkflowOut.model_validate(wf).model_dump()
    out["versions"] = [
        {"id": v.id, "version": v.version, "changelog": v.changelog, "created_at": v.created_at}
        for v in versions
    ]
    out["packages"] = [
        {
            "id": p.id,
            "version": p.version,
            "sha256_checksum": p.sha256_checksum,
            "source_type": p.source_type,
            "verified": p.verified,
            "quarantined": p.quarantined,
            "created_at": p.created_at,
        }
        for p in packages
    ]
    out["recent_runs"] = [
        {
            "id": r.id,
            "status": r.status,
            "model_provider_used": r.model_provider_used,
            "used_fallback": r.used_fallback,
            "created_at": r.created_at,
        }
        for r in runs
    ]
    return out


@router.put("/{workflow_id}", response_model=WorkflowOut)
def update_workflow(
    workflow_id: str, payload: WorkflowUpdateRequest, db: Session = Depends(get_db)
):
    wf = db.get(Workflow, workflow_id)
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    manifest = dict(wf.manifest_json or {})
    if payload.name is not None:
        manifest["name"] = payload.name
    if payload.description is not None:
        manifest["description"] = payload.description
    if payload.version is not None:
        manifest["version"] = payload.version
    if payload.category is not None:
        manifest["category"] = payload.category
    if payload.permissions is not None:
        manifest["permissions"] = payload.permissions
    if payload.prompt_template is not None:
        manifest["prompt_template"] = payload.prompt_template
    if payload.categories is not None:
        manifest["categories"] = payload.categories
    if payload.input_schema is not None:
        manifest["input_schema"] = payload.input_schema.model_dump()
    if payload.validation_rules is not None:
        manifest["validation_rules"] = payload.validation_rules.model_dump()

    try:
        WorkflowLoader.validate_manifest_dict(manifest)
        updated = upsert_workflow_from_manifest(
            db,
            manifest,
            is_builtin=wf.is_builtin,
            is_quarantined=False,
        )
        db.commit()
        db.refresh(updated)
        return updated
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.delete("/{workflow_id}")
def delete_workflow(workflow_id: str, db: Session = Depends(get_db)):
    wf = db.get(Workflow, workflow_id)
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if wf.is_builtin:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Built-in workflows cannot be deleted.",
        )
    db.delete(wf)
    db.commit()
    return {"deleted": True, "workflow_id": workflow_id}
