"""AI Model Provider status, configuration, and live structured-output testing."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from worklet.config import clear_provider_api_key, get_settings, set_provider_api_key
from worklet.database import get_db
from worklet.engine.ai_adapter import ModelAdapter, invalidate_provider_status_cache
from worklet.models.db_models import ModelConfiguration
from worklet.models.schemas import ApiKeysUpdate, ModelConfigUpdate

router = APIRouter(prefix="/api/models", tags=["Models"])


def _get_or_create_config(db: Session) -> ModelConfiguration:
    cfg = db.get(ModelConfiguration, 1)
    if cfg is None:
        cfg = ModelConfiguration(id=1)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


@router.get("/status")
def get_model_status(db: Session = Depends(get_db)):
    cfg = _get_or_create_config(db)
    settings = get_settings()
    adapter = ModelAdapter(
        provider=cfg.provider,
        model_name=cfg.model_name,
        ollama_base_url=cfg.ollama_base_url,
        gemini_model=cfg.gemini_model,
        groq_model=cfg.groq_model,
        openai_compat_base_url=cfg.openai_compat_base_url,
        openai_compat_model=cfg.openai_compat_model,
        openai_compat_api_key_env=cfg.openai_compat_api_key_env,
        timeout_seconds=cfg.timeout_seconds,
    )
    status = adapter.check_status()
    return {
        "provider": status.provider,
        "model_name": status.model_name,
        "available": status.available,
        "message": status.message,
        "ollama_base_url": cfg.ollama_base_url,
        "gemini_model": cfg.gemini_model,
        "gemini_key_configured": settings.has_gemini_key(),
        "gemini_key_masked": settings.get_masked_key("GEMINI_API_KEY"),
        "groq_model": cfg.groq_model,
        "groq_key_configured": settings.has_groq_key(),
        "groq_key_masked": settings.get_masked_key("GROQ_API_KEY"),
        "openai_compat_base_url": cfg.openai_compat_base_url,
        "openai_compat_model": cfg.openai_compat_model,
        "openai_compat_api_key_env": cfg.openai_compat_api_key_env,
        "timeout_seconds": cfg.timeout_seconds,
        "allow_fallback": cfg.allow_fallback,
        "fallback_ready": True,
    }


@router.get("/providers")
def list_providers(db: Session = Depends(get_db)):
    cfg = _get_or_create_config(db)
    settings = get_settings()
    ollama_status = ModelAdapter(
        provider="ollama",
        model_name=cfg.model_name if cfg.provider == "ollama" else settings.worklet_ollama_model,
        ollama_base_url=cfg.ollama_base_url,
        timeout_seconds=cfg.timeout_seconds,
    ).check_status()
    gemini_status = ModelAdapter(
        provider="gemini",
        gemini_model=cfg.gemini_model,
        timeout_seconds=cfg.timeout_seconds,
    ).check_status()
    groq_status = ModelAdapter(
        provider="groq",
        groq_model=cfg.groq_model,
        timeout_seconds=cfg.timeout_seconds,
    ).check_status()
    fallback_status = ModelAdapter(provider="fallback").check_status()

    return {
        "active_provider": cfg.provider,
        "providers": [
            {
                "id": "ollama",
                "name": "Ollama (Local)",
                "available": ollama_status.available,
                "model_name": ollama_status.model_name,
                "message": ollama_status.message,
                "requires_api_key": False,
            },
            {
                "id": "gemini",
                "name": "Google Gemini (Optional Cloud)",
                "available": gemini_status.available,
                "model_name": gemini_status.model_name,
                "message": gemini_status.message,
                "requires_api_key": True,
                "api_key_configured": settings.has_gemini_key(),
            },
            {
                "id": "groq",
                "name": "Groq (Optional Cloud)",
                "available": groq_status.available,
                "model_name": groq_status.model_name,
                "message": groq_status.message,
                "requires_api_key": True,
                "api_key_configured": settings.has_groq_key(),
            },
            {
                "id": "fallback",
                "name": "Deterministic Rules (Offline Fallback)",
                "available": True,
                "model_name": "deterministic-rules",
                "message": fallback_status.message,
                "requires_api_key": False,
            },
        ],
    }


@router.put("/config")
def update_model_config(payload: ModelConfigUpdate, db: Session = Depends(get_db)):
    cfg = _get_or_create_config(db)
    cfg.provider = payload.provider
    cfg.model_name = payload.model_name
    cfg.ollama_base_url = payload.ollama_base_url
    cfg.gemini_model = payload.gemini_model
    cfg.groq_model = payload.groq_model
    cfg.openai_compat_base_url = payload.openai_compat_base_url
    cfg.openai_compat_model = payload.openai_compat_model
    cfg.openai_compat_api_key_env = payload.openai_compat_api_key_env
    cfg.timeout_seconds = payload.timeout_seconds
    cfg.allow_fallback = payload.allow_fallback
    db.commit()
    db.refresh(cfg)
    invalidate_provider_status_cache()
    return get_model_status(db)


@router.put("/keys")
def update_api_keys(payload: ApiKeysUpdate, db: Session = Depends(get_db)):
    """Save Gemini and/or Groq API keys to local gitignored .env (never stored in SQLite)."""
    try:
        if payload.gemini_api_key is not None and payload.gemini_api_key.strip():
            set_provider_api_key("gemini", payload.gemini_api_key)
        if payload.groq_api_key is not None and payload.groq_api_key.strip():
            set_provider_api_key("groq", payload.groq_api_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    invalidate_provider_status_cache()
    return get_model_status(db)


@router.delete("/keys/{provider}")
def delete_api_key(provider: Literal["gemini", "groq"], db: Session = Depends(get_db)):
    """Clear a stored provider API key from local .env and process environment."""
    clear_provider_api_key(provider)
    invalidate_provider_status_cache()
    return get_model_status(db)


@router.post("/test")
def test_model_adapter(db: Session = Depends(get_db)):
    cfg = _get_or_create_config(db)
    adapter = ModelAdapter(
        provider=cfg.provider,
        model_name=cfg.model_name,
        ollama_base_url=cfg.ollama_base_url,
        gemini_model=cfg.gemini_model,
        groq_model=cfg.groq_model,
        timeout_seconds=cfg.timeout_seconds,
    )
    sample_files = [
        {
            "filename": "DBMS_Unit1.pdf",
            "extension": ".pdf",
            "content_excerpt": "Database management systems, SQL normalization, ER diagrams.",
        }
    ]
    out = adapter.classify_documents(
        sample_files,
        use_ai=(cfg.provider != "fallback"),
        allow_fallback=cfg.allow_fallback,
    )
    return {
        "success": True,
        "provider_used": out.provider_used,
        "model_used": out.model_used,
        "used_fallback": out.used_fallback,
        "fallback_reason": out.fallback_reason,
        "sample_output": out.response.model_dump(),
    }
