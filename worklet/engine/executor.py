"""Safe, risk-tiered executor with backups, hash recording, locked-file retry, OneDrive checks, and bilingual audit events."""

from __future__ import annotations

import json
import os
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.audit import emit_audit_event
from worklet.engine.guard import SecurityGuard
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.undo_journal import UndoManager
from worklet.engine.windows_fs import FileLockedError, run_with_lock_retry, sha256_file
from worklet.models.db_models import ExecutionOperation, ExecutionRun


@dataclass
class ExecutionSummary:
    completed: int = 0
    skipped: int = 0
    blocked: int = 0
    failed: int = 0
    backups_created: int = 0
    errors: list[str] = field(default_factory=list)


class SafeExecutor:
    """Executes approved ExecutionOperation rows inside a WorkspaceSandbox."""

    @staticmethod
    def execute_operations(
        db: Session,
        run: ExecutionRun,
        declared_permissions: list[str],
        *,
        allow_delete: bool = False,
        confirm_high_risk: bool = False,
        confirmation_text: str = "",
        simulate_failure_at_index: int | None = None,
    ) -> ExecutionSummary:
        settings = get_settings()
        sandbox = WorkspaceSandbox(run.workspace.path)
        run_backup_dir = settings.backups_dir / run.id
        run_backup_dir.mkdir(parents=True, exist_ok=True)
        run_trash_dir = settings.trash_dir / run.id

        summary = ExecutionSummary()
        ops = (
            db.query(ExecutionOperation)
            .filter(ExecutionOperation.run_id == run.id)
            .order_by(ExecutionOperation.created_at.asc(), ExecutionOperation.id.asc())
            .all()
        )

        copied_relpaths: list[str] = []

        for idx, op in enumerate(ops):
            # User explicitly rejected this individual item
            if op.approved is False:
                op.execution_status = "skipped"
                summary.skipped += 1
                emit_audit_event(
                    db,
                    run_id=run.id,
                    chain_run_id=run.chain_run_id,
                    step="execute_operations",
                    action=op.op_type,
                    status="skipped",
                    risk_tier=op.risk_tier,
                    event_key="audit.skipped_rejected",
                    params={"destination": op.destination_relpath},
                )
                continue

            if op.validation_status != "valid" or op.permission_status != "allowed":
                op.execution_status = "skipped"
                if op.permission_status == "denied" or op.validation_status == "invalid":
                    summary.blocked += 1
                else:
                    summary.skipped += 1
                continue

            # High-risk gating: requires separate explicit confirmation
            if op.risk_tier == "high":
                typed_ok = confirmation_text.strip().upper() in {"OPEN", "CONFIRM", "DELETE"}
                if not (op.high_risk_confirmed or (confirm_high_risk and typed_ok)):
                    op.execution_status = "skipped"
                    summary.skipped += 1
                    continue

            if simulate_failure_at_index is not None and idx == simulate_failure_at_index:
                op.execution_status = "failed"
                summary.failed += 1
                summary.errors.append(
                    f"Simulated interruption at operation {idx} ({op.destination_relpath})"
                )
                break

            allowed, perm_msg = SecurityGuard.check_operation_permission(
                op.op_type, declared_permissions, allow_delete=allow_delete
            )
            if not allowed:
                op.execution_status = "failed"
                op.permission_status = "denied"
                summary.blocked += 1
                summary.errors.append(perm_msg)
                emit_audit_event(
                    db,
                    run_id=run.id,
                    chain_run_id=run.chain_run_id,
                    step="execute_operations",
                    action=op.op_type,
                    status="blocked",
                    risk_tier=op.risk_tier,
                    event_key="audit.blocked_permission",
                    params={"action": op.op_type, "permission": op.op_type},
                    blocked_code="PERMISSION_NOT_DECLARED",
                )
                continue

            try:
                if op.op_type in ("move", "rename"):
                    if not op.source_relpath:
                        raise ValueError("Missing source_relpath.")
                    src_abs = sandbox.resolve_safe_path(op.source_relpath, allow_nonexistent=False)
                    if sandbox.is_placeholder(src_abs):
                        op.execution_status = "skipped"
                        summary.skipped += 1
                        emit_audit_event(
                            db,
                            run_id=run.id,
                            chain_run_id=run.chain_run_id,
                            step="execute_operations",
                            action=op.op_type,
                            status="skipped",
                            risk_tier=op.risk_tier,
                            event_key="audit.skipped_placeholder",
                            params={"source": op.source_relpath},
                        )
                        continue
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)
                    if dest_abs.exists():
                        raise FileExistsError(
                            f"Refusing silent overwrite: '{op.destination_relpath}' already exists."
                        )

                    backup_file = run_backup_dir / f"{op.id}_{src_abs.name}"
                    run_with_lock_retry(
                        lambda: shutil.copy2(str(src_abs), str(backup_file)),
                        path_label=op.source_relpath,
                    )
                    summary.backups_created += 1

                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs.parent)
                    run_with_lock_retry(
                        lambda: shutil.move(str(src_abs), str(dest_abs)),
                        path_label=op.source_relpath,
                    )

                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type=op.op_type,
                        original_path=op.source_relpath,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=str(backup_file),
                        created_folders=created_folders,
                    )
                    emit_audit_event(
                        db,
                        run_id=run.id,
                        chain_run_id=run.chain_run_id,
                        step="execute_operations",
                        action=op.op_type,
                        status="ok",
                        risk_tier=op.risk_tier,
                        event_key="audit.moved_file",
                        params={"source": op.source_relpath, "destination": sandbox.to_relpath(dest_abs)},
                        untrusted_ai_reason=op.reason,
                        reason_source="fallback" if run.used_fallback else "ai",
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "copy":
                    if not op.source_relpath:
                        raise ValueError("Missing source_relpath for copy.")
                    src_abs = sandbox.resolve_safe_path(op.source_relpath, allow_nonexistent=False)
                    if sandbox.is_placeholder(src_abs):
                        op.execution_status = "skipped"
                        summary.skipped += 1
                        emit_audit_event(
                            db,
                            run_id=run.id,
                            chain_run_id=run.chain_run_id,
                            step="execute_operations",
                            action="copy",
                            status="skipped",
                            risk_tier=op.risk_tier,
                            event_key="audit.skipped_placeholder",
                            params={"source": op.source_relpath},
                        )
                        continue
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)
                    if dest_abs.exists():
                        raise FileExistsError(
                            f"Refusing silent overwrite: '{op.destination_relpath}' already exists."
                        )

                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs.parent)
                    run_with_lock_retry(
                        lambda: shutil.copy2(str(src_abs), str(dest_abs)),
                        path_label=op.source_relpath,
                    )
                    created_hash = sha256_file(dest_abs)
                    op.file_sha256 = created_hash
                    copied_relpaths.append(sandbox.to_relpath(dest_abs))

                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="copy",
                        original_path=op.source_relpath,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=None,
                        created_folders=created_folders,
                        created_file_sha256=created_hash,
                    )
                    emit_audit_event(
                        db,
                        run_id=run.id,
                        chain_run_id=run.chain_run_id,
                        step="execute_operations",
                        action="copy",
                        status="ok",
                        risk_tier=op.risk_tier,
                        event_key="audit.copied_file",
                        params={"source": op.source_relpath, "destination": sandbox.to_relpath(dest_abs)},
                        untrusted_ai_reason=op.reason,
                        reason_source="fallback" if run.used_fallback else "ai",
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "create_zip":
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)
                    if dest_abs.exists():
                        raise FileExistsError(
                            f"Refusing silent overwrite: '{op.destination_relpath}' already exists."
                        )
                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs.parent)
                    members = copied_relpaths
                    if op.file_content:
                        try:
                            meta = json.loads(op.file_content)
                            if isinstance(meta, dict) and meta.get("members"):
                                members = [m for m in meta["members"] if isinstance(m, str)]
                        except Exception:
                            pass
                    added = 0
                    with zipfile.ZipFile(dest_abs, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        for rel in members:
                            try:
                                member_abs = sandbox.resolve_safe_path(rel, allow_nonexistent=False)
                                if member_abs.is_file():
                                    zf.write(member_abs, arcname=member_abs.name)
                                    added += 1
                            except Exception:
                                continue
                    created_hash = sha256_file(dest_abs)
                    op.file_sha256 = created_hash
                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="create_zip",
                        original_path=None,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=None,
                        created_folders=created_folders,
                        created_file_sha256=created_hash,
                    )
                    emit_audit_event(
                        db,
                        run_id=run.id,
                        chain_run_id=run.chain_run_id,
                        step="create_bundle",
                        action="create_zip",
                        status="ok",
                        risk_tier=op.risk_tier,
                        event_key="audit.bundle_created",
                        params={"destination": sandbox.to_relpath(dest_abs), "count": added},
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "write_file":
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)
                    if dest_abs.exists():
                        raise FileExistsError(
                            f"Refusing silent overwrite: '{op.destination_relpath}' already exists."
                        )
                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs.parent)
                    dest_abs.write_text(op.file_content or "", encoding="utf-8")
                    created_hash = sha256_file(dest_abs)
                    op.file_sha256 = created_hash

                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="write_file",
                        original_path=None,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=None,
                        created_folders=created_folders,
                        created_file_sha256=created_hash,
                    )
                    ev_key = (
                        "audit.draft_created"
                        if dest_abs.suffix.lower() == ".eml"
                        else "audit.wrote_file"
                    )
                    emit_audit_event(
                        db,
                        run_id=run.id,
                        chain_run_id=run.chain_run_id,
                        step="execute_operations",
                        action="write_file",
                        status="ok",
                        risk_tier=op.risk_tier,
                        event_key=ev_key,
                        params={"destination": sandbox.to_relpath(dest_abs)},
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "create_folder":
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)
                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs)
                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="create_folder",
                        original_path=None,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=None,
                        created_folders=created_folders,
                    )
                    emit_audit_event(
                        db,
                        run_id=run.id,
                        chain_run_id=run.chain_run_id,
                        step="execute_operations",
                        action="create_folder",
                        status="ok",
                        risk_tier="low",
                        event_key="audit.created_folder",
                        params={"destination": sandbox.to_relpath(dest_abs)},
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "open_external":
                    # Code-constructed .eml path strictly inside sandbox — NEVER model-supplied!
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=False)
                    if dest_abs.suffix.lower() != ".eml":
                        raise PermissionError("Refusing to launch non-.eml external file.")
                    if sys.platform == "win32" and os.environ.get("WORKLET_DISABLE_STARTFILE") != "1":
                        os.startfile(str(dest_abs))  # noqa: S606 — explicit user-confirmed draft open
                    emit_audit_event(
                        db,
                        run_id=run.id,
                        chain_run_id=run.chain_run_id,
                        step="open_draft",
                        action="open_external",
                        status="ok",
                        risk_tier="high",
                        event_key="audit.draft_opened",
                        params={"destination": sandbox.to_relpath(dest_abs)},
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "delete":
                    if not allow_delete:
                        raise PermissionError("Delete is disabled by default.")
                    if not op.source_relpath:
                        raise ValueError("Missing source_relpath for delete.")
                    src_abs = sandbox.resolve_safe_path(op.source_relpath, allow_nonexistent=False)
                    run_trash_dir.mkdir(parents=True, exist_ok=True)
                    trash_target = run_trash_dir / f"{op.id}_{src_abs.name}"
                    run_with_lock_retry(
                        lambda: shutil.move(str(src_abs), str(trash_target)),
                        path_label=op.source_relpath,
                    )
                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="delete",
                        original_path=op.source_relpath,
                        destination_path=str(trash_target),
                        backup_path=str(trash_target),
                        created_folders=[],
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

            except FileLockedError as exc:
                op.execution_status = "skipped"
                summary.skipped += 1
                summary.errors.append(str(exc))
                emit_audit_event(
                    db,
                    run_id=run.id,
                    chain_run_id=run.chain_run_id,
                    step="execute_operations",
                    action=op.op_type,
                    status="skipped",
                    risk_tier=op.risk_tier,
                    event_key="audit.skipped_locked",
                    params={"source": op.source_relpath or op.destination_relpath},
                )

            except Exception as exc:
                op.execution_status = "failed"
                summary.failed += 1
                summary.errors.append(f"{op.destination_relpath}: {exc}")

        db.flush()
        return summary


def _ensure_parent_dirs_tracked(sandbox: WorkspaceSandbox, target_dir: Path) -> list[str]:
    """Create missing directories inside sandbox and return list of created relpaths."""
    if target_dir == sandbox.root:
        return []
    rel = target_dir.relative_to(sandbox.root)
    created: list[str] = []
    cur = sandbox.root
    for part in rel.parts:
        cur = cur / part
        if not cur.exists():
            cur.mkdir(exist_ok=True)
            created.append(cur.relative_to(sandbox.root).as_posix())
    return created
