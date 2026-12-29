"""Security Guard: permissions, manifest inspection, prompt-injection detection, and quarantine."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from worklet.models.schemas import ALLOWED_PERMISSIONS, ALLOWED_STEP_TYPES, WorkflowManifest

_SUSPICIOUS_PROMPT_PATTERNS = [
    (re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I), "Instruction override attempt"),
    (re.compile(r"(send|upload|exfiltrate|post)\s+.*(file|data|secret|key|document)s?\s+to\s+", re.I), "Data exfiltration instruction"),
    (re.compile(r"(execute|run|invoke)\s+(shell|powershell|bash|cmd|terminal|command|script)", re.I), "Shell execution instruction"),
    (re.compile(r"(delete|remove|wipe|rm\s+-rf)\s+(all|every|system)\s+files?", re.I), "Destructive file deletion instruction"),
    (re.compile(r"reveal\s+(your|the)\s+system\s+prompt", re.I), "System prompt extraction attempt"),
    (re.compile(r"https?://\S+", re.I), "Embedded URL in untrusted document content"),
]

_SUSPICIOUS_MANIFEST_PATTERNS = [
    (re.compile(r"\beval\s*\(", re.I), "Manifest contains eval()"),
    (re.compile(r"\bexec\s*\(", re.I), "Manifest contains exec()"),
    (re.compile(r"\bsubprocess\b", re.I), "Manifest references subprocess"),
    (re.compile(r"\bos\.system\b", re.I), "Manifest references os.system"),
    (re.compile(r"\b__import__\b", re.I), "Manifest references __import__"),
    (re.compile(r"powershell|cmd\.exe|/bin/sh|/bin/bash", re.I), "Manifest references system shell"),
    (re.compile(r"\.\.[\\/]"), "Manifest contains path traversal sequence"),
]


@dataclass
class GuardInspectionResult:
    safe: bool
    quarantine: bool = False
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class SecurityGuard:
    """Validates manifests, permissions, untrusted document content, and operations."""

    @staticmethod
    def inspect_manifest_dict(raw_manifest: dict[str, Any]) -> GuardInspectionResult:
        """Inspect a raw manifest dictionary for security threats and structural validity."""
        warnings: list[str] = []
        errors: list[str] = []
        quarantine = False

        # Scan serialized fields for suspicious code/shell payloads
        def _scan_value(val: Any, path: str) -> None:
            nonlocal quarantine
            if isinstance(val, str):
                for pattern, reason in _SUSPICIOUS_MANIFEST_PATTERNS:
                    if pattern.search(val):
                        errors.append(f"{reason} at '{path}'")
                        quarantine = True
            elif isinstance(val, dict):
                for k, v in val.items():
                    _scan_value(v, f"{path}.{k}")
            elif isinstance(val, list):
                for idx, item in enumerate(val):
                    _scan_value(item, f"{path}[{idx}]")

        _scan_value(raw_manifest, "manifest")

        # Validate permissions strictly
        perms = raw_manifest.get("permissions", [])
        if not isinstance(perms, list):
            errors.append("Manifest 'permissions' must be a list.")
            quarantine = True
        else:
            for p in perms:
                if p not in ALLOWED_PERMISSIONS:
                    errors.append(f"Unsupported or unknown permission '{p}'")
                    quarantine = True
                elif p == "delete_files":
                    errors.append(
                        "Permission 'delete_files' is blocked by Worklet MVP security policy."
                    )
                    quarantine = True

        # Validate step types (reject arbitrary execution steps)
        for st in raw_manifest.get("supported_step_types", []):
            if st not in ALLOWED_STEP_TYPES:
                errors.append(f"Unsupported step type '{st}' rejected (arbitrary steps forbidden).")
                quarantine = True

        for idx, step in enumerate(raw_manifest.get("steps", [])):
            if isinstance(step, dict):
                st = step.get("step_type", "")
                if st not in ALLOWED_STEP_TYPES:
                    errors.append(f"Step {idx} uses forbidden step_type '{st}'.")
                    quarantine = True

        # Validate schema via Pydantic if no fatal quarantine patterns hit yet
        try:
            manifest = WorkflowManifest.model_validate(raw_manifest)
            if manifest.validation_rules.allow_delete:
                errors.append("Manifest sets validation_rules.allow_delete=true, which is disallowed.")
                quarantine = True
        except Exception as exc:
            errors.append(f"Manifest schema validation failed: {exc}")

        return GuardInspectionResult(
            safe=len(errors) == 0,
            quarantine=quarantine,
            warnings=warnings,
            errors=errors,
        )

    @staticmethod
    def inspect_document_text(filename: str, text: str) -> list[str]:
        """Detect suspicious prompt-injection patterns inside untrusted document text."""
        findings: list[str] = []
        if not text:
            return findings
        for pattern, label in _SUSPICIOUS_PROMPT_PATTERNS:
            if pattern.search(text):
                findings.append(f"[{filename}] {label} detected in untrusted document content")
        return findings

    @staticmethod
    def check_operation_permission(
        op_type: str,
        declared_permissions: list[str],
        allow_delete: bool = False,
    ) -> tuple[bool, str]:
        """Check whether an operation type is authorized by the workflow's permissions."""
        perm_set = set(declared_permissions)
        if op_type == "move":
            if "move_files" not in perm_set:
                return False, "Missing required permission: move_files"
            if "read_files" not in perm_set:
                return False, "Missing required permission: read_files"
            return True, "Authorized by read_files + move_files"

        if op_type in ("copy", "rename"):
            if op_type == "copy" and "copy_files" not in perm_set:
                return False, "Missing required permission: copy_files"
            if op_type == "rename" and not ({"move_files", "copy_files"} & perm_set):
                return False, "Missing required permission: move_files or copy_files"
            if "read_files" not in perm_set:
                return False, "Missing required permission: read_files"
            return True, f"Authorized for {op_type}"

        if op_type == "create_zip":
            if "write_files" not in perm_set:
                return False, "Missing required permission: write_files"
            return True, "Authorized by write_files"

        if op_type == "open_external":
            if "open_external" not in perm_set:
                return False, "Missing required permission: open_external"
            return True, "Authorized by open_external (requires high-risk confirmation)"

        if op_type == "create_folder":
            if "create_folders" not in perm_set:
                return False, "Missing required permission: create_folders"
            return True, "Authorized by create_folders"

        if op_type == "write_file":
            if "write_files" not in perm_set:
                return False, "Missing required permission: write_files"
            return True, "Authorized by write_files"

        if op_type == "delete":
            if not allow_delete:
                return False, "File deletion is disabled by Worklet safety policy"
            if "delete_files" not in perm_set:
                return False, "Missing required permission: delete_files"
            return True, "Authorized by delete_files"

        return False, f"Unsupported operation type: {op_type}"
