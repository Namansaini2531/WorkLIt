"""Portable Workflow Packaging routes: export, import ZIP, install GitHub, verify, download."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.packager import PackageSecurityError, WorkflowPackager
from worklet.models.db_models import Workflow, WorkflowPackage
from worklet.models.schemas import (
    PackageExportRequest,
    PackageImportGitHubRequest,
    PackageVerifyRequest,
    WorkflowOut,
    WorkflowPackageOut,
)

router = APIRouter(prefix="/api/packages", tags=["Packages"])


@router.get("", response_model=list[WorkflowPackageOut])
def list_packages(db: Session = Depends(get_db)):
    return db.query(WorkflowPackage).order_by(WorkflowPackage.created_at.desc()).all()


@router.post("/export", response_model=WorkflowPackageOut)
def export_package(payload: PackageExportRequest, db: Session = Depends(get_db)):
    wf = (
        db.query(Workflow)
        .filter((Workflow.id == payload.workflow_id) | (Workflow.slug == payload.workflow_id))
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if wf.is_quarantined:
        raise HTTPException(status_code=400, detail="Cannot export a quarantined workflow.")
    return WorkflowPackager.export_package(db, wf)


@router.post("/import")
async def import_package(
    file: UploadFile = File(...),
    expected_checksum: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        wf, pkg = WorkflowPackager.import_zip_bytes(
            db,
            content,
            file.filename or "package.zip",
            expected_checksum=expected_checksum,
        )
        return {
            "imported": True,
            "workflow": WorkflowOut.model_validate(wf).model_dump(),
            "package": WorkflowPackageOut.model_validate(pkg).model_dump(),
        }
    except PackageSecurityError as exc:
        raise HTTPException(status_code=400, detail=f"Package quarantined/rejected: {exc}")


@router.post("/install-github")
def install_from_github(payload: PackageImportGitHubRequest, db: Session = Depends(get_db)):
    try:
        wf, pkg = WorkflowPackager.install_from_github(db, payload.repo_url)
        return {
            "imported": True,
            "workflow": WorkflowOut.model_validate(wf).model_dump(),
            "package": WorkflowPackageOut.model_validate(pkg).model_dump(),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"GitHub install failed: {exc}")


@router.post("/verify")
def verify_package(payload: PackageVerifyRequest, db: Session = Depends(get_db)):
    if not payload.package_id:
        raise HTTPException(status_code=400, detail="package_id is required.")
    pkg = db.get(WorkflowPackage, payload.package_id)
    if pkg is None:
        raise HTTPException(status_code=404, detail="Package not found")

    expected = payload.expected_checksum or pkg.sha256_checksum
    ok, details, notes = WorkflowPackager.verify_zip_archive(
        Path(pkg.package_path), expected_checksum=expected
    )
    pkg.verified = ok
    pkg.verification_notes = notes
    db.commit()
    return {
        "verified": ok,
        "notes": notes,
        "actual_checksum": details.get("actual_checksum"),
        "expected_checksum": expected,
        "quarantine": details.get("quarantine", False),
    }


@router.post("/verify-upload")
async def verify_uploaded_package(
    file: UploadFile = File(...),
    expected_checksum: str | None = Form(default=None),
):
    content = await file.read()
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    try:
        ok, details, notes = WorkflowPackager.verify_zip_archive(
            tmp_path, expected_checksum=expected_checksum
        )
        return {
            "verified": ok,
            "notes": notes,
            "actual_checksum": details.get("actual_checksum"),
            "quarantine": details.get("quarantine", False),
        }
    finally:
        tmp_path.unlink(missing_ok=True)


@router.get("/{package_id}/download")
def download_package(package_id: str, db: Session = Depends(get_db)):
    pkg = db.get(WorkflowPackage, package_id)
    if pkg is None:
        raise HTTPException(status_code=404, detail="Package not found")
    path = Path(pkg.package_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Package archive missing on disk")
    return FileResponse(
        path=str(path),
        media_type="application/zip",
        filename=f"{pkg.slug}-{pkg.version}.zip",
    )
