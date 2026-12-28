"""Undo Journal and safe hash-verified rollback manager."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from worklet.engine.audit import emit_audit_event
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.windows_fs import run_with_lock_retry, sha256_file
from worklet.models.db_models import ExecutionOperation, ExecutionRun, UndoJournal


@dataclass
class UndoResult:
    run_id: str
    success: bool
    restored_count: int
    failed_count: int
    skipped_modified_count: int = 0
    modified_files: list[str] = field(default_factory=list)
    removed_folders: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class UndoManager:
    """Records executed operations and performs hash-verified, safe rollbacks."""

    @staticmethod
    def record_entry(
        db: Session,
        *,
        run_id: str,
        operation_id: str,
        op_type: str,
        original_path: str | None,
        destination_path: str,
        backup_path: str | None,
        created_folders: list[str],
        created_file_sha256: str | None = None,
    ) -> UndoJournal:
        entry = UndoJournal(
            run_id=run_id,
            operation_id=operation_id,
            op_type=op_type,
            original_path=original_path,
            destination_path=destination_path,
            backup_path=backup_path,
            created_file_sha256=created_file_sha256,
            created_folders=created_folders,
            status="recorded",
        )
        db.add(entry)
        db.flush()
        return entry

    @staticmethod
    def undo_run(
        db: Session,
        run: ExecutionRun,
        *,
        force_remove_modified: bool = False,
    ) -> UndoResult:
        """Roll back recorded operations in reverse order, verifying hashes before deleting created files."""
        sandbox = WorkspaceSandbox(run.workspace.path)
        entries = (
            db.query(UndoJournal)
            .filter(UndoJournal.run_id == run.id, UndoJournal.status == "recorded")
            .order_by(UndoJournal.created_at.desc(), UndoJournal.id.desc())
            .all()
        )

        if not entries:
            return UndoResult(
                run_id=run.id,
                success=False,
                restored_count=0,
                failed_count=0,
                errors=["No recorded undo journal entries found for this run."],
            )

        restored = 0
        failed = 0
        skipped_modified = 0
        modified_files: list[str] = []
        errors: list[str] = []
        folders_to_prune: set[str] = set()

        for entry in entries:
            try:
                if entry.op_type == "open_external":
                    # External app launches cannot be undone
                    entry.status = "not_undoable"
                    continue

                if entry.op_type in ("move", "rename"):
                    if not entry.original_path:
                        raise ValueError("Missing original_path in undo journal entry.")

                    dest_abs = sandbox.resolve_safe_path(
                        entry.destination_path, allow_nonexistent=True
                    )
                    orig_abs = sandbox.resolve_safe_path(
                        entry.original_path, allow_nonexistent=True
                    )
                    orig_abs.parent.mkdir(parents=True, exist_ok=True)

                    if orig_abs.exists():
                        raise FileExistsError(
                            f"Cannot restore '{entry.original_path}': path already exists."
                        )

                    if dest_abs.exists():
                        run_with_lock_retry(
                            lambda: shutil.move(str(dest_abs), str(orig_abs)),
                            path_label=entry.destination_path,
                        )
                    elif entry.backup_path and Path(entry.backup_path).exists():
                        shutil.copy2(entry.backup_path, str(orig_abs))
                    else:
                        raise FileNotFoundError(
                            f"Neither destination '{entry.destination_path}' nor backup exists."
                        )

                elif entry.op_type == "delete":
                    if entry.original_path and entry.backup_path and Path(entry.backup_path).exists():
                        orig_abs = sandbox.resolve_safe_path(
                            entry.original_path, allow_nonexistent=True
                        )
                        orig_abs.parent.mkdir(parents=True, exist_ok=True)
                        if not orig_abs.exists():
                            shutil.move(entry.backup_path, str(orig_abs))

                elif entry.op_type in ("copy", "write_file", "create_zip"):
                    dest_abs = sandbox.resolve_safe_path(
                        entry.destination_path, allow_nonexistent=True
                    )
                    if entry.backup_path and Path(entry.backup_path).exists():
                        dest_abs.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(entry.backup_path, str(dest_abs))
                    elif dest_abs.exists():
                        # Verify SHA-256 hash matches what Worklet created before removing!
                        if entry.created_file_sha256 and not force_remove_modified:
                            current_hash = sha256_file(dest_abs)
                            if current_hash != entry.created_file_sha256:
                                entry.modified_by_user_warning = True
                                skipped_modified += 1
                                modified_files.append(entry.destination_path)
                                emit_audit_event(
                                    db,
                                    run_id=run.id,
                                    chain_run_id=run.chain_run_id,
                                    step="undo",
                                    action="skip_modified",
                                    status="skipped",
                                    risk_tier="high",
                                    event_key="audit.undo_modified_warning",
                                    params={"destination": entry.destination_path},
                                )
                                continue
                        run_with_lock_retry(
                            lambda: dest_abs.unlink(),
                            path_label=entry.destination_path,
                        )

                for folder_rel in entry.created_folders or []:
                    folders_to_prune.add(folder_rel)

                entry.status = "undone"
                entry.undone_at = datetime.now(timezone.utc)
                op = db.get(ExecutionOperation, entry.operation_id)
                if op is not None:
                    op.execution_status = "rolled_back"
                restored += 1

            except Exception as exc:
                entry.status = "undo_failed"
                entry.error_message = str(exc)
                failed += 1
                errors.append(f"{entry.destination_path}: {exc}")

        # Remove empty folders created during execution (deepest paths first)
        removed_folders: list[str] = []
        for folder_rel in sorted(folders_to_prune, key=lambda p: len(Path(p).parts), reverse=True):
            try:
                folder_abs = sandbox.resolve_safe_path(folder_rel, allow_nonexistent=True)
                if folder_abs.exists() and folder_abs.is_dir() and not any(folder_abs.iterdir()):
                    folder_abs.rmdir()
                    removed_folders.append(folder_rel)
            except Exception:
                pass

        if failed == 0 and skipped_modified == 0:
            run.status = "undone"
            run.undone_at = datetime.now(timezone.utc)
        elif failed == 0 and skipped_modified > 0:
            run.status = "undone"
            run.undone_at = datetime.now(timezone.utc)
            run.error_message = f"Skipped {skipped_modified} file(s) modified after creation: {', '.join(modified_files)}"
        else:
            run.error_message = "; ".join(errors)

        emit_audit_event(
            db,
            run_id=run.id,
            chain_run_id=run.chain_run_id,
            step="undo",
            action="undo_run",
            status="ok" if failed == 0 else "error",
            risk_tier="low",
            event_key="audit.undo_completed",
            params={"count": restored},
        )
        db.commit()
        return UndoResult(
            run_id=run.id,
            success=(failed == 0),
            restored_count=restored,
            failed_count=failed,
            skipped_modified_count=skipped_modified,
            modified_files=modified_files,
            removed_folders=removed_folders,
            errors=errors,
        )
