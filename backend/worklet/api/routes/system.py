"""System health, configuration, and aggregated Dashboard overview routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from worklet import __version__ as WORKLET_VERSION
from worklet.config import get_settings
from worklet.database import get_db
from worklet.engine.ai_adapter import ModelAdapter
from worklet.models.db_models import (
    ApplicationSettings,
    AuditEvent,
    ExecutionRun,
    ModelConfiguration,
    ProfileSettings,
    RegisteredWorkspace,
    TrustTest,
    Workflow,
    WorkflowPackage,
)
from worklet.models.schemas import ApplicationSettingsUpdate, ProfileSettingsUpdate

router = APIRouter(tags=["System"])


def _get_or_create_settings(db: Session) -> ApplicationSettings:
    s = db.get(ApplicationSettings, 1)
    if s is None:
        s = ApplicationSettings(id=1)
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


@router.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    wf_count = db.query(Workflow).count()
    return {
        "status": "ok",
        "service": "worklet",
        "version": WORKLET_VERSION,
        "workflows_count": wf_count,
    }


def _get_or_create_profile(db: Session) -> ProfileSettings:
    p = db.get(ProfileSettings, 1)
    if p is None:
        settings = get_settings()
        p = ProfileSettings(id=1, profile_name=settings.profile_name, language=settings.worklet_default_lang)
        db.add(p)
        db.commit()
        db.refresh(p)
    return p


@router.get("/api/system/profile")
def get_profile_settings(db: Session = Depends(get_db)):
    p = _get_or_create_profile(db)
    settings = get_settings()
    return {
        "profile_name": settings.profile_name,
        "data_dir": str(settings.data_dir),
        "language": p.language,
        "allow_delete_to_trash": p.allow_delete_to_trash,
        "theme": p.theme,
    }


@router.put("/api/system/profile")
def update_profile_settings(payload: ProfileSettingsUpdate, db: Session = Depends(get_db)):
    p = _get_or_create_profile(db)
    if payload.language is not None:
        p.language = payload.language
    if payload.theme is not None:
        p.theme = payload.theme
        app_cfg = _get_or_create_settings(db)
        app_cfg.theme = payload.theme
    if payload.allow_delete_to_trash is not None:
        p.allow_delete_to_trash = payload.allow_delete_to_trash
    db.commit()
    db.refresh(p)
    return get_profile_settings(db)


@router.get("/api/system/config")
def get_system_config(db: Session = Depends(get_db)):
    app_cfg = _get_or_create_settings(db)
    settings = get_settings()
    return {
        "version": WORKLET_VERSION,
        "environment": settings.worklet_env,
        "default_workspace_id": app_cfg.default_workspace_id,
        "allow_delete": False,
        "max_file_size_mb": app_cfg.max_file_size_mb,
        "max_extract_chars": app_cfg.max_extract_chars,
        "max_files_per_scan": app_cfg.max_files_per_scan,
        "theme": app_cfg.theme,
        "gemini_key_configured": settings.has_gemini_key(),
        "groq_key_configured": settings.has_groq_key(),
    }


@router.put("/api/system/config")
def update_system_config(payload: ApplicationSettingsUpdate, db: Session = Depends(get_db)):
    app_cfg = _get_or_create_settings(db)
    if payload.default_workspace_id is not None:
        app_cfg.default_workspace_id = payload.default_workspace_id
    if payload.max_file_size_mb is not None:
        app_cfg.max_file_size_mb = payload.max_file_size_mb
    if payload.max_extract_chars is not None:
        app_cfg.max_extract_chars = payload.max_extract_chars
    if payload.max_files_per_scan is not None:
        app_cfg.max_files_per_scan = payload.max_files_per_scan
    if payload.theme is not None:
        app_cfg.theme = payload.theme
    db.commit()
    db.refresh(app_cfg)
    return get_system_config(db)


@router.get("/api/system/overview")
def get_dashboard_overview(db: Session = Depends(get_db)):
    """Real database-backed overview metrics for the Dashboard (no fabricated stats)."""
    workflows = db.query(Workflow).order_by(Workflow.created_at.desc()).all()
    runs = db.query(ExecutionRun).order_by(ExecutionRun.created_at.desc()).all()
    workspaces = db.query(RegisteredWorkspace).all()
    packages = db.query(WorkflowPackage).all()
    trust_tests = db.query(TrustTest).order_by(TrustTest.executed_at.desc()).limit(20).all()

    completed_runs = sum(1 for r in runs if r.status == "completed")
    failed_runs = sum(1 for r in runs if r.status == "failed")
    undone_runs = sum(1 for r in runs if r.status == "undone")
    pending_runs = sum(1 for r in runs if r.status in ("scanned", "preview_ready"))

    passed_tests = sum(1 for t in trust_tests if t.status == "passed")
    failed_tests = sum(1 for t in trust_tests if t.status == "failed")

    cfg = db.get(ModelConfiguration, 1)
    adapter = (
        ModelAdapter(
            provider=cfg.provider,
            model_name=cfg.model_name,
            ollama_base_url=cfg.ollama_base_url,
            gemini_model=cfg.gemini_model,
            groq_model=cfg.groq_model,
            timeout_seconds=cfg.timeout_seconds,
        )
        if cfg
        else ModelAdapter()
    )
    model_status = adapter.check_status()

    return {
        "counts": {
            "workflows": len(workflows),
            "quarantined_workflows": sum(1 for w in workflows if w.is_quarantined),
            "workspaces": len(workspaces),
            "packages": len(packages),
            "total_runs": len(runs),
            "completed_runs": completed_runs,
            "failed_runs": failed_runs,
            "undone_runs": undone_runs,
            "pending_approval_runs": pending_runs,
            "recent_tests_passed": passed_tests,
            "recent_tests_failed": failed_tests,
            "blocked_events": db.query(AuditEvent).filter(AuditEvent.blocked_code.isnot(None)).count(),
        },
        "model_status": {
            "provider": model_status.provider,
            "model_name": model_status.model_name,
            "available": model_status.available,
            "message": model_status.message,
        },
        "recent_runs": [
            {
                "id": r.id,
                "workflow_id": r.workflow_id,
                "workflow_name": r.workflow.name if r.workflow else "",
                "workspace_name": r.workspace.name if r.workspace else "",
                "status": r.status,
                "model_provider_used": r.model_provider_used,
                "used_fallback": r.used_fallback,
                "created_at": r.created_at,
            }
            for r in runs[:8]
        ],
        "recent_trust_tests": [
            {
                "id": t.id,
                "workflow_id": t.workflow_id,
                "category": t.category,
                "test_name": t.test_name,
                "status": t.status,
                "details": t.details,
                "executed_at": t.executed_at,
            }
            for t in trust_tests[:10]
        ],
    }
