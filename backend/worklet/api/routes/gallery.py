"""Offline-first Workflow Gallery API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.gallery import install_from_gallery, load_gallery
from worklet.engine.packager import PackageSecurityError, build_permission_prompt_payload
from worklet.models.schemas import WorkflowOut, WorkflowPackageOut

router = APIRouter(prefix="/api/gallery", tags=["Gallery"])


@router.get("")
def get_gallery(db: Session = Depends(get_db)):
    return load_gallery(db)


@router.post("/{entry_id}/install")
def install_gallery_workflow(
    entry_id: str, lang: str = "en", db: Session = Depends(get_db)
):
    try:
        wf, pkg = install_from_gallery(db, entry_id, auto_accept_permissions=False)
        return {
            "imported": True,
            "requires_consent": wf.needs_consent,
            "permission_prompt": build_permission_prompt_payload(wf, pkg, lang=lang),
            "workflow": WorkflowOut.model_validate(wf).model_dump(),
            "package": WorkflowPackageOut.model_validate(pkg).model_dump(),
        }
    except PackageSecurityError as exc:
        raise HTTPException(status_code=400, detail=f"Gallery install rejected: {exc}")
