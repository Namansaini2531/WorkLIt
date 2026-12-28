"""Safe, transactional-style file operation executor with backup creation."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.guard import SecurityGuard
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.undo_journal import UndoManager
from worklet.models.db_models import ExecutionOperation, ExecutionRun


@dataclass
class ExecutionSummary:
    completed: int = 0
    skipped: int = 0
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
        simulate_failure_at_index: int | None = None,
    ) -> ExecutionSummary:
        settings = get_settings()
        sandbox = WorkspaceSandbox(run.workspace.path)
        run_backup_dir = settings.backups_dir / run.id
        run_backup_dir.mkdir(parents=True, exist_ok=True)

        summary = ExecutionSummary()
        ops = (
            db.query(ExecutionOperation)
            .filter(ExecutionOperation.run_id == run.id)
            .order_by(ExecutionOperation.id.asc())
            .all()
        )

        for idx, op in enumerate(ops):
            if op.validation_status != "valid" or op.permission_status != "allowed":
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
                summary.failed += 1
                summary.errors.append(perm_msg)
                continue

            try:
                if op.op_type == "move":
                    if not op.source_relpath:
                        raise ValueError("Missing source_relpath for move.")
                    src_abs = sandbox.resolve_safe_path(op.source_relpath, allow_nonexistent=False)
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)

                    if dest_abs.exists():
                        raise FileExistsError(
                            f"Refusing silent overwrite: '{op.destination_relpath}' already exists."
                        )

                    # Backup original file before modifying workspace
                    backup_file = run_backup_dir / f"{op.id}_{src_abs.name}"
                    shutil.copy2(str(src_abs), str(backup_file))
                    summary.backups_created += 1

                    # Track any newly created parent folders inside sandbox
                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs.parent)

                    shutil.move(str(src_abs), str(dest_abs))

                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="move",
                        original_path=sandbox.to_relpath(src_abs)
                        if src_abs.exists()
                        else op.source_relpath,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=str(backup_file),
                        created_folders=created_folders,
                    )
                    op.execution_status = "completed"
                    summary.completed += 1

                elif op.op_type == "write_file":
                    dest_abs = sandbox.resolve_safe_path(op.destination_relpath, allow_nonexistent=True)
                    backup_path_str: str | None = None
                    if dest_abs.exists():
                        raise FileExistsError(
                            f"Refusing silent overwrite: '{op.destination_relpath}' already exists."
                        )

                    created_folders = _ensure_parent_dirs_tracked(sandbox, dest_abs.parent)
                    dest_abs.write_text(op.file_content or "", encoding="utf-8")

                    UndoManager.record_entry(
                        db,
                        run_id=run.id,
                        operation_id=op.id,
                        op_type="write_file",
                        original_path=None,
                        destination_path=sandbox.to_relpath(dest_abs),
                        backup_path=backup_path_str,
                        created_folders=created_folders,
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
                    op.execution_status = "completed"
                    summary.completed += 1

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
