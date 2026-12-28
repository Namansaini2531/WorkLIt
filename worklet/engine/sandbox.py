"""Workspace sandbox and filesystem boundary enforcement."""

from __future__ import annotations

import os
import re
from pathlib import Path

from worklet.config import PROJECT_ROOT, get_settings


class SandboxError(PermissionError):
    """Raised when a path or operation violates workspace sandbox boundaries."""


_SENSITIVE_DIR_NAMES = {
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".kube",
    "system32",
    "syswow64",
}

_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


def is_sensitive_location(path: Path) -> bool:
    """Return True if path points to a sensitive OS, credential, or Worklet internal directory."""
    resolved = path.resolve()
    parts_lower = {p.lower() for p in resolved.parts}
    if parts_lower & _SENSITIVE_DIR_NAMES:
        return True

    # Block OS root directories and Windows/Program Files
    s_lower = str(resolved).lower().rstrip("\\/")
    blocked_prefixes = [
        "c:\\windows",
        "c:\\program files",
        "c:\\program files (x86)",
        "c:\\programdata",
        "/etc",
        "/usr",
        "/bin",
        "/sbin",
        "/var",
        "/root",
        "/system",
    ]
    for prefix in blocked_prefixes:
        if s_lower == prefix or s_lower.startswith(prefix + os.sep) or s_lower.startswith(prefix + "/"):
            return True

    # Never allow registering the root drive itself or user home root
    if resolved == resolved.anchor or str(resolved) == resolved.anchor:
        return True
    if resolved == Path.home().resolve():
        return True

    # Protect Worklet internal data dir and source code directory
    settings = get_settings()
    for protected in (settings.data_dir, PROJECT_ROOT / "worklet"):
        p_res = protected.resolve()
        if resolved == p_res or p_res.is_relative_to(resolved) or resolved.is_relative_to(p_res):
            # Allow demo_data inside PROJECT_ROOT, only block worklet/ and .worklet_data/
            return True

    return False


class WorkspaceSandbox:
    """Enforces strict filesystem containment inside a single approved workspace."""

    def __init__(self, workspace_root: str | Path) -> None:
        raw = Path(workspace_root)
        if not raw.exists() or not raw.is_dir():
            raise SandboxError(f"Workspace directory does not exist: {workspace_root}")
        if raw.is_symlink():
            raise SandboxError("Workspace root itself cannot be a symbolic link.")
        self.root = raw.resolve()
        if is_sensitive_location(self.root):
            raise SandboxError(f"Access to sensitive directory is denied: {self.root}")

    @classmethod
    def validate_registration_path(cls, workspace_path: str | Path) -> Path:
        """Validate a user-chosen path before registering it as an approved workspace."""
        sandbox = cls(workspace_path)
        return sandbox.root

    def resolve_safe_path(
        self, rel_or_subpath: str, *, allow_nonexistent: bool = True
    ) -> Path:
        """Resolve a relative path inside the workspace, rejecting traversal and symlink escapes."""
        if not rel_or_subpath or "\x00" in rel_or_subpath:
            raise SandboxError("Invalid or empty path.")

        cleaned = rel_or_subpath.strip()
        if cleaned.startswith("\\\\") or cleaned.startswith("//"):
            raise SandboxError(f"UNC or network paths are not permitted: {rel_or_subpath}")
        if _WINDOWS_DRIVE_RE.match(cleaned) or os.path.isabs(cleaned):
            raise SandboxError(f"Absolute paths are not permitted inside workspace operations: {rel_or_subpath}")

        norm_parts = Path(cleaned).parts
        if any(part == ".." for part in norm_parts):
            raise SandboxError(f"Path traversal ('..') detected: {rel_or_subpath}")
        if any(part in {".git", ".env", ".ssh"} for part in norm_parts):
            raise SandboxError(f"Access to protected path component is denied: {rel_or_subpath}")

        candidate = self.root / cleaned

        # Check every existing ancestor / component for symlink escapes
        current = self.root
        for part in norm_parts:
            if part in ("", "."):
                continue
            current = current / part
            if current.is_symlink():
                target = current.resolve()
                if not target.is_relative_to(self.root):
                    raise SandboxError(
                        f"Symbolic link escape rejected: {rel_or_subpath} -> {target}"
                    )

        resolved = candidate.resolve()
        if not resolved.is_relative_to(self.root):
            raise SandboxError(
                f"Path escapes approved workspace ({self.root}): {rel_or_subpath}"
            )
        if resolved == self.root:
            raise SandboxError("Operation target cannot be the workspace root itself.")
        if not allow_nonexistent and not resolved.exists():
            raise SandboxError(f"Target path does not exist: {rel_or_subpath}")
        return resolved

    def to_relpath(self, path: Path) -> str:
        """Convert an absolute path inside the workspace to normalized POSIX-style relpath."""
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise SandboxError(f"Path is outside workspace: {path}")
        return resolved.relative_to(self.root).as_posix()

    def sanitize_category_name(self, category: str) -> str:
        """Sanitize an AI-suggested category into a single safe folder name."""
        # Strip path separators, traversal, and illegal filename chars
        cleaned = re.sub(r"[\\/:*?\"<>|]+", "_", category.strip())
        cleaned = cleaned.replace("..", "_").strip(". ")
        if not cleaned or cleaned in {".", ".."}:
            return "Uncategorized"
        return cleaned[:64]
