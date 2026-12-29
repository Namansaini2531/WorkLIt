"""Plain-language bilingual AuditEvent and first-class BlockedAction emitter."""

from __future__ import annotations

import html
from typing import Any

from sqlalchemy.orm import Session

from worklet.engine.i18n import render_bilingual
from worklet.models.db_models import AuditEvent, ExecutionRun

BLOCKED_CODES = {
    "PATH_OUTSIDE_WORKSPACE",
    "INJECTION_SUSPECTED",
    "PERMISSION_NOT_DECLARED",
    "UNSUPPORTED_OPERATION",
    "PACKAGE_REJECTED",
}


def sanitize_untrusted_reason(text: str | None, max_len: int = 320) -> str:
    """Escape and length-limit untrusted model-generated display strings."""
    if not text:
        return ""
    cleaned = " ".join(str(text).replace("\x00", "").split())
    truncated = cleaned[:max_len] + ("…" if len(cleaned) > max_len else "")
    return html.escape(truncated, quote=False)


def emit_audit_event(
    db: Session,
    *,
    run_id: str | None = None,
    chain_run_id: str | None = None,
    step: str,
    action: str,
    status: str,
    risk_tier: str = "low",
    event_key: str,
    params: dict[str, Any] | None = None,
    blocked_code: str | None = None,
    untrusted_ai_reason: str | None = None,
    reason_source: str = "deterministic",
) -> AuditEvent:
    """Create and persist a deterministic bilingual AuditEvent row."""
    safe_params = params or {}
    msg_en, msg_hi = render_bilingual(event_key, **safe_params)

    event = AuditEvent(
        run_id=run_id,
        chain_run_id=chain_run_id,
        step=step,
        action=action,
        status=status,
        risk_tier=risk_tier,
        event_key=event_key,
        params_json=safe_params,
        blocked_code=blocked_code if blocked_code in BLOCKED_CODES else None,
        message_en=msg_en,
        message_hi=msg_hi,
        ai_reason_escaped=sanitize_untrusted_reason(untrusted_ai_reason),
        reason_source=reason_source,
    )
    db.add(event)
    if blocked_code and run_id:
        run = db.get(ExecutionRun, run_id)
        if run is not None:
            run.blocked_events_count = (run.blocked_events_count or 0) + 1
    db.flush()
    return event


def serialize_audit_event(ev: AuditEvent, lang: str = "en") -> dict[str, Any]:
    return {
        "id": ev.id,
        "run_id": ev.run_id,
        "chain_run_id": ev.chain_run_id,
        "step": ev.step,
        "action": ev.action,
        "status": ev.status,
        "risk_tier": ev.risk_tier,
        "event_key": ev.event_key,
        "blocked_code": ev.blocked_code,
        "is_blocked": ev.blocked_code is not None or ev.status == "blocked",
        "message": ev.message_hi if lang == "hi" else ev.message_en,
        "message_en": ev.message_en,
        "message_hi": ev.message_hi,
        "ai_reason": ev.ai_reason_escaped,
        "reason_source": ev.reason_source,
        "params": ev.params_json,
        "created_at": ev.created_at,
    }
