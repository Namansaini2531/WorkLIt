"""Plan Checker: validates every proposed filesystem operation before preview or execution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from worklet.engine.guard import SecurityGuard
from worklet.engine.sandbox import SandboxError, WorkspaceSandbox
from worklet.models.schemas import ALLOWED_OP_TYPES


@dataclass
class ProposedOperation:
    op_type: str
    source_relpath: str | None
    destination_relpath: str
    category: str
    reason: str
    file_content: str | None = None
    permission_status: str = "allowed"
    validation_status: str = "valid"
    validation_message: str = "Validated"
    collision_resolved: bool = False


class PlanChecker:
    """Validates proposed operations against sandbox rules, permissions, existence, and collisions."""

    def __init__(
        self,
        sandbox: WorkspaceSandbox,
        declared_permissions: list[str],
        *,
        allow_delete: bool = False,
        prevent_overwrite: bool = True,
    ) -> None:
        self.sandbox = sandbox
        self.declared_permissions = declared_permissions
        self.allow_delete = allow_delete
        self.prevent_overwrite = prevent_overwrite

    def validate_plan(self, operations: list[ProposedOperation]) -> list[ProposedOperation]:
        """Validate every operation and resolve duplicate destination filenames safely."""
        reserved_destinations: set[str] = set()
        validated: list[ProposedOperation] = []

        for op in operations:
            # 1. Check supported op type
            if op.op_type not in ALLOWED_OP_TYPES:
                op.permission_status = "denied"
                op.validation_status = "invalid"
                op.validation_message = f"Unsupported operation type: {op.op_type}"
                validated.append(op)
                continue

            # 2. Check permissions
            allowed, perm_msg = SecurityGuard.check_operation_permission(
                op.op_type, self.declared_permissions, allow_delete=self.allow_delete
            )
            if not allowed:
                op.permission_status = "denied"
                op.validation_status = "invalid"
                op.validation_message = perm_msg
                validated.append(op)
                continue
            op.permission_status = "allowed"

            # 3. Validate source file if applicable
            if op.op_type == "move":
                if not op.source_relpath:
                    op.validation_status = "invalid"
                    op.validation_message = "Move operation requires source_relpath."
                    validated.append(op)
                    continue
                try:
                    src_abs = self.sandbox.resolve_safe_path(
                        op.source_relpath, allow_nonexistent=False
                    )
                    if not src_abs.is_file():
                        op.validation_status = "invalid"
                        op.validation_message = f"Source is not a regular file: {op.source_relpath}"
                        validated.append(op)
                        continue
                except SandboxError as exc:
                    op.validation_status = "invalid"
                    op.validation_message = str(exc)
                    validated.append(op)
                    continue

            # 4. Validate destination path within sandbox
            try:
                dest_abs = self.sandbox.resolve_safe_path(
                    op.destination_relpath, allow_nonexistent=True
                )
            except SandboxError as exc:
                op.validation_status = "invalid"
                op.validation_message = str(exc)
                validated.append(op)
                continue

            # 5. Skip no-op moves where source == destination
            if op.op_type == "move" and op.source_relpath:
                src_norm = self.sandbox.to_relpath(
                    self.sandbox.resolve_safe_path(op.source_relpath, allow_nonexistent=True)
                )
                dest_norm = self.sandbox.to_relpath(dest_abs)
                if src_norm == dest_norm:
                    op.validation_status = "skipped"
                    op.validation_message = "File is already at destination."
                    validated.append(op)
                    continue

            # 6. Collision detection & safe deduplication
            dest_rel_norm = self.sandbox.to_relpath(dest_abs)
            if op.op_type in ("move", "write_file"):
                resolved_rel, was_renamed = self._resolve_collision(
                    dest_abs, dest_rel_norm, reserved_destinations
                )
                if was_renamed:
                    if self.prevent_overwrite:
                        op.destination_relpath = resolved_rel
                        op.collision_resolved = True
                        op.validation_message = (
                            f"Collision avoided: renamed destination to '{resolved_rel}'."
                        )
                    else:
                        op.validation_status = "invalid"
                        op.validation_message = f"Destination collision: '{dest_rel_norm}'"
                        validated.append(op)
                        continue
                reserved_destinations.add(op.destination_relpath.lower())

            op.validation_status = "valid"
            if not op.collision_resolved:
                op.validation_message = f"{perm_msg}; path verified inside workspace"
            validated.append(op)

        return validated

    def _resolve_collision(
        self,
        dest_abs: Path,
        dest_rel: str,
        reserved: set[str],
    ) -> tuple[str, bool]:
        """If destination already exists on disk or in reserved plan set, append _1, _2, ..."""
        if not dest_abs.exists() and dest_rel.lower() not in reserved:
            return dest_rel, False

        parent = Path(dest_rel).parent
        stem = Path(dest_rel).stem
        suffix = Path(dest_rel).suffix

        for idx in range(1, 1000):
            candidate_name = f"{stem}_{idx}{suffix}"
            candidate_rel = (
                (parent / candidate_name).as_posix()
                if str(parent) not in ("", ".")
                else candidate_name
            )
            candidate_abs = self.sandbox.resolve_safe_path(candidate_rel, allow_nonexistent=True)
            if not candidate_abs.exists() and candidate_rel.lower() not in reserved:
                return candidate_rel, True

        return dest_rel, True
