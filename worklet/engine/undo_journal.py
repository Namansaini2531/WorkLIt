"""Undo Journal and safe rollback manager."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from worklet.engine.sandbox import WorkspaceSandbox
from worklet.models.db_models import ExecutionOperation, ExecutionRun, UndoJournal


@dataclass
class UndoResult:
    run_id: str
    success: bool
    restored_count: int
    failed_count: int
    removed_folders: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class UndoManager:
    """Handles recording and safely rolling back executed filesystem operations."""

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
    ) -> UndoJournal:
        entry = UndoJournal(
            run_id=run_id,
            operation_id=operation_id,
            op_type=op_type,
            original_path=original_path,
            destination_path=destination_path,
            backup_path=backup_path,
            created_folders=created_folders,
            status="recorded",
        )
        db.add(entry)
        db.flush()
        return entry

    @staticmethod
    def undo_run(db: Session, run: ExecutionRun) -> UndoResult:
        """Roll back all recorded operations for a completed or failed run in reverse order."""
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
        errors: list[str] = []
        folders_to_prune: set[str] = set()

        for entry in entries:
            try:
                if entry.op_type == "move":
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
                        shutil.move(str(dest_abs), str(orig_abs))
                    elif entry.backup_path and Path(entry.backup_path).exists():
                        shutil.copy2(entry.backup_path, str(orig_abs))
                    else:
                        raise FileNotFoundError(
                            f"Neither destination '{entry.destination_path}' nor backup exists."
                        )

                elif entry.op_type == "write_file":
                    dest_abs = sandbox.resolve_safe_path(
                        entry.destination_path, allow_nonexistent=True
                    )
                    if entry.backup_path and Path(entry.backup_path).exists():
                        dest_abs.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(entry.backup_path, str(dest_abs))
                    elif dest_abs.exists():
                        dest_abs.unlink()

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

        if failed == 0:
            run.status = "undone"
            run.undone_at = datetime.now(timezone.utc)
        else:
            run.error_message = "; ".join(errors)

        db.commit()
        return UndoResult(
            run_id=run.id,
            success=(failed == 0),
            restored_count=restored,
            failed_count=failed,
            removed_folders=removed_folders,
            errors=errors,
        )
