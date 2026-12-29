"""Workspace sandbox and filesystem boundary enforcement."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable

from worklet.config import PROJECT_ROOT, get_settings
from worklet.engine.windows_fs import (
    WINDOWS_MAX_PATH,
    is_onedrive_placeholder,
    is_reparse_point,
    is_unc_or_device_path,
    validate_windows_component,
    validate_windows_path_length,
)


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

    # Protect Worklet internal data dir and backend source directory
    settings = get_settings()
    for protected in (settings.data_dir, PROJECT_ROOT / "backend"):
        p_res = protected.resolve()
        if resolved == p_res or p_res.is_relative_to(resolved) or resolved.is_relative_to(p_res):
            # Allow demo_data inside PROJECT_ROOT, only block backend/ and .worklet_data/
            return True

    return False


class WorkspaceSandbox:
    """Enforces strict filesystem containment inside a single approved workspace."""

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        stat_fn: Callable[[Path], os.stat_result] = os.lstat,
        check_max_path: bool = True,
    ) -> None:
        raw = Path(workspace_root)
        if is_unc_or_device_path(str(workspace_root)):
            raise SandboxError(f"UNC or network workspace paths are denied: {workspace_root}")
        if not raw.exists() or not raw.is_dir():
            raise SandboxError(f"Workspace directory does not exist: {workspace_root}")
        if is_reparse_point(raw, stat_fn=stat_fn):
            raise SandboxError("Workspace root itself cannot be a symbolic link or junction (reparse point).")
        self.stat_fn = stat_fn
        self.check_max_path = check_max_path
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
        """Resolve a relative path inside the workspace, rejecting traversal, junctions, symlinks, and Windows hazards."""
        if not rel_or_subpath or "\x00" in rel_or_subpath:
            raise SandboxError("Invalid or empty path.")

        cleaned = rel_or_subpath.strip()
        if is_unc_or_device_path(cleaned):
            raise SandboxError(f"UNC or network paths are not permitted: {rel_or_subpath}")
        if _WINDOWS_DRIVE_RE.match(cleaned) or os.path.isabs(cleaned):
            raise SandboxError(f"Absolute paths are not permitted inside workspace operations: {rel_or_subpath}")

        norm_parts = Path(cleaned.replace("\\", "/")).parts
        if any(part == ".." for part in norm_parts):
            raise SandboxError(f"Path traversal ('..') detected: {rel_or_subpath}")
        if any(part.lower() in {".git", ".env", ".ssh"} for part in norm_parts):
            raise SandboxError(f"Access to protected path component is denied: {rel_or_subpath}")

        for part in norm_parts:
            if part in ("", "."):
                continue
            ok, err = validate_windows_component(part)
            if not ok:
                raise SandboxError(f"{err} (in '{rel_or_subpath}')")

        candidate = self.root.joinpath(*[p for p in norm_parts if p not in ("", ".")])

        # Check every existing ancestor / component for symlinks & NTFS reparse points (junctions)
        current = self.root
        for part in norm_parts:
            if part in ("", "."):
                continue
            current = current / part
            if is_reparse_point(current, stat_fn=self.stat_fn):
                raise SandboxError(
                    f"Reparse point / junction / symbolic link rejected: {rel_or_subpath}"
                )

        if self.check_max_path:
            len_ok, len_err = validate_windows_path_length(candidate, WINDOWS_MAX_PATH)
            if not len_ok:
                raise SandboxError(len_err or "Path exceeds Windows MAX_PATH.")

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

    def is_placeholder(self, path: Path) -> bool:
        """Check whether a file inside this sandbox is an online-only OneDrive placeholder."""
        return is_onedrive_placeholder(path, stat_fn=self.stat_fn)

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
