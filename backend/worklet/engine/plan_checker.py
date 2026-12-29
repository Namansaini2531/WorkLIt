"""Plan Checker: validates every proposed operation, assigns risk tiers, resolves case-insensitive collisions, and records BlockedAction codes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from worklet.engine.guard import SecurityGuard
from worklet.engine.sandbox import SandboxError, WorkspaceSandbox
from worklet.engine.windows_fs import case_insensitive_exists
from worklet.models.schemas import ALLOWED_OP_TYPES, RISK_TIER_BY_OP


@dataclass
class ProposedOperation:
    op_type: str
    source_relpath: str | None
    destination_relpath: str
    category: str
    reason: str
    file_content: str | None = None
    risk_tier: str = "medium"
    is_undoable: bool = True
    version_flag: str | None = None
    permission_status: str = "allowed"
    validation_status: str = "valid"
    validation_message: str = "Validated"
    blocked_code: str | None = None
    collision_resolved: bool = False


class PlanChecker:
    """Validates proposed operations against sandbox rules, permissions, existence, risk tier, and Windows collisions."""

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
        """Validate every operation and resolve duplicate destination filenames safely (case-insensitive)."""
        reserved_destinations: set[str] = set()
        validated: list[ProposedOperation] = []

        for op in operations:
            op.risk_tier = RISK_TIER_BY_OP.get(op.op_type, "high")
            if op.op_type == "open_external":
                op.is_undoable = False

            # 1. Check supported op type (never allow shell/network/arbitrary ops)
            if op.op_type not in ALLOWED_OP_TYPES:
                op.permission_status = "denied"
                op.validation_status = "invalid"
                op.blocked_code = "UNSUPPORTED_OPERATION"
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
                op.blocked_code = (
                    "UNSUPPORTED_OPERATION"
                    if op.op_type == "delete" and not self.allow_delete
                    else "PERMISSION_NOT_DECLARED"
                )
                op.validation_message = perm_msg
                validated.append(op)
                continue
            op.permission_status = "allowed"

            # 3. Validate source file if applicable
            if op.op_type in ("move", "copy", "rename", "delete"):
                if not op.source_relpath:
                    op.validation_status = "invalid"
                    op.blocked_code = "UNSUPPORTED_OPERATION"
                    op.validation_message = f"{op.op_type} operation requires source_relpath."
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
                    if self.sandbox.is_placeholder(src_abs):
                        op.validation_status = "skipped"
                        op.validation_message = "Skipped online-only OneDrive placeholder file (no silent download)."
                        validated.append(op)
                        continue
                except SandboxError as exc:
                    op.validation_status = "invalid"
                    op.blocked_code = "PATH_OUTSIDE_WORKSPACE"
                    op.validation_message = str(exc)
                    validated.append(op)
                    continue

            # 4. Validate destination path within sandbox (rejects traversal, junctions, reserved names, >260 chars)
            try:
                dest_abs = self.sandbox.resolve_safe_path(
                    op.destination_relpath, allow_nonexistent=True
                )
            except SandboxError as exc:
                op.validation_status = "invalid"
                op.blocked_code = "PATH_OUTSIDE_WORKSPACE"
                op.validation_message = str(exc)
                validated.append(op)
                continue

            # 5. Extra safety for open_external: path must be code-generated .eml inside workspace
            if op.op_type == "open_external":
                if dest_abs.suffix.lower() != ".eml":
                    op.validation_status = "invalid"
                    op.blocked_code = "UNSUPPORTED_OPERATION"
                    op.validation_message = "open_external is restricted strictly to generated .eml draft files."
                    validated.append(op)
                    continue
                op.validation_status = "valid"
                op.risk_tier = "high"
                op.is_undoable = False
                op.validation_message = "High-risk external draft launch (NOT UNDOABLE; requires separate confirmation)"
                validated.append(op)
                continue

            # 6. Skip no-op moves/renames where source == destination (case-insensitive on Windows)
            if op.op_type in ("move", "rename") and op.source_relpath:
                src_norm = self.sandbox.to_relpath(
                    self.sandbox.resolve_safe_path(op.source_relpath, allow_nonexistent=True)
                )
                dest_norm = self.sandbox.to_relpath(dest_abs)
                if src_norm.lower() == dest_norm.lower():
                    op.validation_status = "skipped"
                    op.validation_message = "File is already at destination."
                    validated.append(op)
                    continue

            # 7. Case-insensitive collision detection & safe deduplication (overwrite stays blocked)
            dest_rel_norm = self.sandbox.to_relpath(dest_abs)
            if op.op_type in ("move", "copy", "rename", "write_file", "create_zip"):
                resolved_rel, was_renamed = self._resolve_collision(
                    dest_abs, dest_rel_norm, reserved_destinations
                )
                if was_renamed:
                    if self.prevent_overwrite:
                        op.destination_relpath = resolved_rel
                        op.collision_resolved = True
                        op.validation_message = (
                            f"Collision avoided (case-insensitive): renamed destination to '{resolved_rel}'."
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
        """If destination collides case-insensitively on disk or in reserved plan set, append _1, _2, ..."""
        parent = Path(dest_rel).parent
        parent_abs = dest_abs.parent
        rel_parent_prefix = "" if str(parent) in ("", ".") else f"{parent.as_posix()}/"

        # Build reserved basenames inside this parent folder
        reserved_names = {
            Path(r).name.lower()
            for r in reserved
            if ("" if str(Path(r).parent) in ("", ".") else f"{Path(r).parent.as_posix()}/").lower()
            == rel_parent_prefix.lower()
        }

        if not case_insensitive_exists(parent_abs, dest_abs.name, reserved_names):
            return dest_rel, False

        stem = Path(dest_rel).stem
        suffix = Path(dest_rel).suffix

        for idx in range(1, 1000):
            candidate_name = f"{stem}_{idx}{suffix}"
            candidate_rel = f"{rel_parent_prefix}{candidate_name}"
            if not case_insensitive_exists(parent_abs, candidate_name, reserved_names):
                return candidate_rel, True

        return dest_rel, True
