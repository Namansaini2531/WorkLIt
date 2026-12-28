"""Windows-first filesystem hardening: Known Folders, reparse points, OneDrive placeholders, reserved names, and locked-file retries."""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")

# Windows file attribute constants (winnt.h)
FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
FILE_ATTRIBUTE_OFFLINE = 0x00001000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
ONEDRIVE_PLACEHOLDER_MASK = (
    FILE_ATTRIBUTE_OFFLINE
    | FILE_ATTRIBUTE_RECALL_ON_OPEN
    | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
)

WINDOWS_MAX_PATH = 260

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *{f"COM{i}" for i in range(1, 10)},
    *{f"LPT{i}" for i in range(1, 10)},
}

_INVALID_WIN_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Known Folder GUIDs (shlobj_core.h)
_KNOWN_FOLDER_GUIDS = {
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
}


class FileLockedError(PermissionError):
    """Raised when a file remains locked by another process after retry."""


class OneDrivePlaceholderError(OSError):
    """Raised when a file is an online-only OneDrive placeholder."""


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid_from_str(guid_str: str) -> _GUID:
    import uuid

    u = uuid.UUID(guid_str)
    data4 = (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:])
    return _GUID(u.time_low, u.time_mid, u.time_hi_version, data4)


def _sh_get_known_folder_path(guid_str: str) -> Path | None:
    """Resolve a Windows Known Folder via SHGetKnownFolderPath (supports OneDrive redirection)."""
    if sys.platform != "win32":
        return None
    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        folder_guid = _guid_from_str(guid_str)
        path_ptr = ctypes.c_wchar_p()
        hr = shell32.SHGetKnownFolderPath(
            ctypes.byref(folder_guid), 0, None, ctypes.byref(path_ptr)
        )
        if hr != 0 or not path_ptr.value:
            return None
        try:
            return Path(path_ptr.value)
        finally:
            ole32.CoTaskMemFree(path_ptr)
    except Exception:
        return None


def get_known_folders() -> dict[str, Path]:
    """Detect Downloads, Documents, and Desktop via Windows Known Folder API with Path.home() fallback."""
    home = Path.home()
    folders: dict[str, Path] = {}
    for name, guid in _KNOWN_FOLDER_GUIDS.items():
        resolved = _sh_get_known_folder_path(guid)
        if resolved is None:
            resolved = home / name
        folders[name] = resolved
    return folders


def is_reparse_point(path: Path, *, stat_fn: Callable[[Path], os.stat_result] = os.lstat) -> bool:
    """Return True if path is a symlink or NTFS reparse point (including junctions)."""
    try:
        st = stat_fn(path)
    except OSError:
        return False
    attrs = getattr(st, "st_file_attributes", 0) or 0
    if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
        return True
    try:
        return path.is_symlink()
    except OSError:
        return False


def is_onedrive_placeholder(
    path: Path, *, stat_fn: Callable[[Path], os.stat_result] = os.lstat
) -> bool:
    """Return True if file attributes indicate an online-only OneDrive/cloud placeholder."""
    try:
        st = stat_fn(path)
    except OSError:
        return False
    attrs = getattr(st, "st_file_attributes", 0) or 0
    return bool(attrs & ONEDRIVE_PLACEHOLDER_MASK)


def is_reserved_windows_name(name: str) -> bool:
    """Check whether a filename/component matches Windows reserved device names."""
    stem = name.split(".", 1)[0].rstrip(" .").upper()
    return stem in _WINDOWS_RESERVED_NAMES


def validate_windows_component(component: str) -> tuple[bool, str | None]:
    """Validate a single path component against Windows naming rules."""
    if not component or component in {".", ".."}:
        return False, f"Invalid path component: '{component}'"
    if "\x00" in component:
        return False, "Path component contains null byte."
    if _INVALID_WIN_CHARS_RE.search(component):
        return False, f"Path component contains invalid Windows character: '{component}'"
    if component.endswith(".") or component.endswith(" "):
        return False, f"Path component cannot end with a dot or space on Windows: '{component}'"
    if is_reserved_windows_name(component):
        return False, f"Reserved Windows device name is not allowed: '{component}'"
    return True, None


def sanitize_windows_filename(name: str, fallback: str = "file") -> str:
    """Sanitize a filename segment into a safe Windows-compatible name."""
    cleaned = _INVALID_WIN_CHARS_RE.sub("_", name.strip())
    cleaned = cleaned.replace("..", "_").rstrip(". ")
    if not cleaned or is_reserved_windows_name(cleaned):
        cleaned = f"{fallback}_{cleaned}" if cleaned else fallback
    return cleaned[:120]


def validate_windows_path_length(path: Path, max_len: int = WINDOWS_MAX_PATH) -> tuple[bool, str | None]:
    """Check whether path exceeds Windows MAX_PATH (260 chars)."""
    s = str(path)
    if len(s) >= max_len:
        return False, f"Path exceeds Windows {max_len}-character limit ({len(s)} chars): '{s[:80]}...'"
    return True, None


def is_unc_or_device_path(raw: str) -> bool:
    """Detect UNC network paths (\\\\server\\share, //server/share) and device paths (\\\\?\\)."""
    cleaned = raw.strip()
    return cleaned.startswith("\\\\") or cleaned.startswith("//")


def case_insensitive_exists(
    parent: Path, target_name: str, reserved_lower: set[str] | None = None
) -> bool:
    """Check if target_name collides case-insensitively on disk or inside reserved names."""
    low = target_name.lower()
    if reserved_lower is not None and low in reserved_lower:
        return True
    if not parent.exists() or not parent.is_dir():
        return False
    try:
        return any(entry.name.lower() == low for entry in parent.iterdir())
    except OSError:
        return (parent / target_name).exists()


def is_locked_file_error(exc: BaseException) -> bool:
    """Return True if an exception represents a Windows sharing violation / locked file (WinError 32)."""
    if isinstance(exc, PermissionError):
        return True
    winerror = getattr(exc, "winerror", None)
    return winerror in (32, 33)


def run_with_lock_retry(
    fn: Callable[[], T],
    *,
    path_label: str = "",
    retry_delay_seconds: float = 0.2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Execute a file operation, retrying once if locked (PermissionError / WinError 32)."""
    try:
        return fn()
    except OSError as exc:
        if not is_locked_file_error(exc):
            raise
        sleep_fn(retry_delay_seconds)
        try:
            return fn()
        except OSError as exc2:
            if is_locked_file_error(exc2):
                raise FileLockedError(
                    f"File is locked by another program after retry: {path_label or exc2}"
                ) from exc2
            raise


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
