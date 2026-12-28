"""Read-only Context Detector: Windows Known Folders, layout classification, and installed apps."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from worklet.engine.scanner import IGNORED_DIRS
from worklet.engine.windows_fs import get_known_folders, is_reparse_point

SUBJECT_DIR_HINTS = {
    "database",
    "dbms",
    "os",
    "operating systems",
    "cn",
    "computer networks",
    "networks",
    "ml",
    "machine learning",
    "dsa",
    "algorithms",
    "math",
    "mathematics",
    "software engineering",
}


@dataclass
class InstalledAppInfo:
    name: str
    detected: bool
    path: str | None = None
    source: str = "not_found"


@dataclass
class ContextReportData:
    workspace_path: str
    layout_type: str  # flat, by-subject, nested
    known_folders: dict[str, dict[str, Any]]
    candidate_workspaces: list[dict[str, str]]
    installed_apps: dict[str, dict[str, Any]]
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _registry_app_path(exe_name: str) -> str | None:
    """Read-only lookup of Windows App Paths registry key (never launches app)."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
                    val, _ = winreg.QueryValueEx(key, None)
                    if val:
                        return str(val).strip('"')
            except OSError:
                continue
    except Exception:
        pass
    return None


def _registry_user_choice_progid(scheme: str) -> str | None:
    """Read-only lookup of default URL protocol handler ProgId (http / mailto)."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        subkey = rf"SOFTWARE\Microsoft\Windows\Shell\Associations\UrlAssociations\{scheme}\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, "ProgId")
            return str(val) if val else None
    except Exception:
        return None


def detect_installed_apps() -> dict[str, dict[str, Any]]:
    """Detect common Windows apps read-only via shutil.which and registry App Paths."""
    apps: dict[str, InstalledAppInfo] = {}

    checks = [
        ("word", "winword.exe", ["winword"]),
        ("excel", "excel.exe", ["excel"]),
        ("libreoffice", "soffice.exe", ["soffice", "libreoffice"]),
        ("vscode", "code.exe", ["code", "code.cmd"]),
    ]

    for app_id, reg_exe, which_names in checks:
        found_path: str | None = None
        source = "not_found"
        for name in which_names:
            w = shutil.which(name)
            if w:
                found_path = w
                source = "PATH"
                break
        if not found_path:
            reg_p = _registry_app_path(reg_exe)
            if reg_p:
                found_path = reg_p
                source = "registry"
        apps[app_id] = InstalledAppInfo(
            name=app_id, detected=bool(found_path), path=found_path, source=source
        )

    browser_progid = _registry_user_choice_progid("https")
    if browser_progid:
        apps["default_browser"] = InstalledAppInfo(
            name="default_browser", detected=True, path=browser_progid, source="registry"
        )
    else:
        fallback_browser = shutil.which("msedge") or shutil.which("chrome") or shutil.which("firefox")
        apps["default_browser"] = InstalledAppInfo(
            name="default_browser",
            detected=bool(fallback_browser),
            path=fallback_browser,
            source="PATH" if fallback_browser else "not_found",
        )

    mail_progid = _registry_user_choice_progid("mailto")
    apps["mail_handler"] = InstalledAppInfo(
        name="mail_handler",
        detected=bool(mail_progid),
        path=mail_progid,
        source="registry" if mail_progid else "not_found",
    )

    return {k: asdict(v) for k, v in apps.items()}


def classify_folder_layout(workspace_path: Path) -> tuple[str, dict[str, Any]]:
    """Classify a workspace directory as 'flat', 'by-subject', or 'nested' without modifying anything."""
    if not workspace_path.exists() or not workspace_path.is_dir():
        return "flat", {"root_files": 0, "subdirs": 0, "max_depth": 0, "subject_dirs": []}

    root_files = 0
    subdirs: list[str] = []
    subject_dirs: list[str] = []
    max_depth = 0
    total_files = 0

    for dirpath, dirnames, filenames in os.walk(workspace_path):
        cur = Path(dirpath)
        if is_reparse_point(cur) and cur != workspace_path:
            dirnames[:] = []
            continue
        dirnames[:] = [
            d
            for d in dirnames
            if d not in IGNORED_DIRS
            and not d.startswith(".")
            and not is_reparse_point(cur / d)
        ]
        rel = cur.relative_to(workspace_path)
        depth = 0 if str(rel) == "." else len(rel.parts)
        if depth > max_depth:
            max_depth = depth

        visible_files = [f for f in filenames if not f.startswith(".")]
        total_files += len(visible_files)

        if depth == 0:
            root_files = len(visible_files)
            subdirs = list(dirnames)
            subject_dirs = [
                d
                for d in dirnames
                if d.lower() in SUBJECT_DIR_HINTS
                or any(h in d.lower() for h in ("assign", "unit", "database", "network", "os", "math", "ml"))
            ]

    if max_depth >= 2:
        layout = "nested"
    elif subdirs and (len(subject_dirs) > 0 or root_files == 0):
        layout = "by-subject"
    else:
        layout = "flat"

    return layout, {
        "root_files": root_files,
        "total_files": total_files,
        "subdirs": len(subdirs),
        "max_depth": max_depth,
        "subject_dirs": subject_dirs,
    }


def detect_context(workspace_path: str | Path | None = None) -> ContextReportData:
    """Perform complete read-only detection of Windows known folders, layout, and installed apps."""
    known = get_known_folders()
    known_info: dict[str, dict[str, Any]] = {}
    candidates: list[dict[str, str]] = []

    for label, path in known.items():
        exists = path.exists() and path.is_dir()
        onedrive_redirected = "onedrive" in str(path).lower()
        known_info[label] = {
            "path": str(path),
            "exists": exists,
            "onedrive_redirected": onedrive_redirected,
        }
        if exists:
            candidates.append({"name": label, "path": str(path)})

    ws = Path(workspace_path) if workspace_path else known.get("Downloads", Path.home())
    layout_type, layout_stats = classify_folder_layout(ws)
    installed_apps = detect_installed_apps()

    return ContextReportData(
        workspace_path=str(ws),
        layout_type=layout_type,
        known_folders=known_info,
        candidate_workspaces=candidates,
        installed_apps=installed_apps,
        summary={
            "layout_type": layout_type,
            "folders_found": sum(1 for v in known_info.values() if v["exists"]),
            "apps_detected": sum(1 for v in installed_apps.values() if v["detected"]),
            "doc_conversion_available": bool(
                installed_apps["word"]["detected"] or installed_apps["libreoffice"]["detected"]
            ),
            **layout_stats,
        },
    )
