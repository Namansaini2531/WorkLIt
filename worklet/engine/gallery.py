"""Offline-first Workflow Gallery backed by bundled registry/index.json and optional cached GitHub raw URL."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.packager import PackageSecurityError, WorkflowPackager, compute_sha256
from worklet.engine.templates import seed_defaults
from worklet.models.db_models import Workflow


def ensure_offline_registry(db: Session | None = None) -> Path:
    """Materialize bundled .worklet packages and registry/index.json with genuine SHA-256 checksums."""
    settings = get_settings()
    reg_dir = settings.registry_path.parent
    pkgs_dir = reg_dir / "packages"
    pkgs_dir.mkdir(parents=True, exist_ok=True)
    index_path = settings.registry_path

    if index_path.exists():
        try:
            existing = json.loads(index_path.read_text(encoding="utf-8"))
            if existing.get("workflows"):
                return index_path
        except Exception:
            pass

    if db is None:
        from worklet.database import session_scope

        with session_scope() as s:
            seed_defaults(s)
            return _write_registry(s, pkgs_dir, index_path)
    return _write_registry(db, pkgs_dir, index_path)


def _write_registry(db: Session, pkgs_dir: Path, index_path: Path) -> Path:
    entries: list[dict[str, Any]] = []
    workflows = (
        db.query(Workflow)
        .filter(Workflow.is_builtin.is_(True), Workflow.is_quarantined.is_(False))
        .order_by(Workflow.slug.asc())
        .all()
    )
    risk_map = {
        "assignment-submission-assistant": "high",
        "study-organizer": "medium",
        "project-analyzer": "medium",
    }

    import tempfile

    for wf in workflows:
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = WorkflowPackager.write_package_directory(wf, Path(tmp))
            pkg_path, checksum = WorkflowPackager.pack_folder(pkg_dir, output_dir=pkgs_dir)
        manifest = wf.manifest_json or {}
        entries.append(
            {
                "id": wf.slug,
                "name": wf.name,
                "version": wf.current_version,
                "author": wf.author,
                "description": wf.description,
                "permission_summary": manifest.get("permissions", []),
                "risk_level": risk_map.get(wf.slug, "medium"),
                "checksum": checksum,
                "download_url": f"registry://packages/{pkg_path.name}",
                "filename": pkg_path.name,
                "platforms": ["windows", "macos", "linux"],
                "trust_summary": None,  # Only populated when a real trust result file exists
            }
        )

    index_path.write_text(
        json.dumps({"schema_version": "1.0", "source": "bundled_offline", "workflows": entries}, indent=2),
        encoding="utf-8",
    )
    return index_path


def load_gallery(db: Session) -> dict[str, Any]:
    """Load gallery entries from bundled offline copy and optional cached GitHub raw URL."""
    settings = get_settings()
    index_path = ensure_offline_registry(db)
    data = json.loads(index_path.read_text(encoding="utf-8"))
    source = "bundled_offline"

    github_url = (settings.worklet_gallery_url or "").strip()
    cache_path = settings.gallery_cache_dir / "index.json"
    if github_url.startswith("https://raw.githubusercontent.com/"):
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(github_url)
                if resp.status_code == 200:
                    remote = resp.json()
                    if isinstance(remote.get("workflows"), list):
                        cache_path.write_text(json.dumps(remote, indent=2), encoding="utf-8")
                        data = remote
                        source = "github_remote"
        except Exception:
            if cache_path.exists():
                try:
                    data = json.loads(cache_path.read_text(encoding="utf-8"))
                    source = "github_cache"
                except Exception:
                    pass

    return {
        "source": source,
        "workflows": data.get("workflows", []),
    }


def install_from_gallery(
    db: Session,
    entry_id: str,
    *,
    auto_accept_permissions: bool = False,
):
    """Install a gallery workflow after verifying its SHA-256 checksum (returns permission prompt payload)."""
    gallery = load_gallery(db)
    entry = next((w for w in gallery["workflows"] if w.get("id") == entry_id), None)
    if entry is None:
        raise PackageSecurityError(f"Gallery workflow '{entry_id}' not found.")

    expected_checksum = entry.get("checksum", "")
    dl_url = entry.get("download_url", "")

    if dl_url.startswith("registry://"):
        rel = dl_url.removeprefix("registry://")
        local_path = (get_settings().registry_path.parent / rel).resolve()
        if not local_path.is_relative_to(get_settings().registry_path.parent.resolve()):
            raise PackageSecurityError("Registry path escaped bundled directory.")
        if not local_path.exists():
            raise PackageSecurityError(f"Bundled package missing: {local_path.name}")
        actual = compute_sha256(local_path)
        if expected_checksum and actual.lower() != expected_checksum.lower():
            raise PackageSecurityError("Gallery package checksum mismatch.")
        return WorkflowPackager.import_zip_bytes(
            db,
            local_path.read_bytes(),
            local_path.name,
            expected_checksum=expected_checksum,
            source_type="gallery_offline",
            auto_accept_permissions=auto_accept_permissions,
        )

    return WorkflowPackager.install_from_github(
        db,
        dl_url,
        expected_checksum=expected_checksum,
        auto_accept_permissions=auto_accept_permissions,
    )
