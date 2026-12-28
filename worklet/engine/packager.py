"""Portable workflow packager: create, export ZIP, SHA-256 verify, and install from ZIP or GitHub."""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.guard import SecurityGuard
from worklet.engine.loader import WorkflowLoader
from worklet.engine.templates import upsert_workflow_from_manifest
from worklet.models.db_models import Workflow, WorkflowPackage

_FORBIDDEN_PACKAGE_EXTENSIONS = {".exe", ".bat", ".cmd", ".ps1", ".sh", ".dll", ".so", ".dylib"}


class PackageSecurityError(ValueError):
    """Raised when a package fails integrity or security checks."""


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class WorkflowPackager:
    """Handles building, exporting, verifying, and installing portable .zip workflow packages."""

    @staticmethod
    def write_package_directory(workflow: Workflow, target_dir: Path) -> Path:
        """Materialize standard portable directory layout for a workflow."""
        pkg_dir = target_dir / workflow.slug
        if pkg_dir.exists():
            shutil.rmtree(pkg_dir)
        (pkg_dir / "prompts").mkdir(parents=True, exist_ok=True)
        (pkg_dir / "configuration").mkdir(parents=True, exist_ok=True)
        (pkg_dir / "tests").mkdir(parents=True, exist_ok=True)
        (pkg_dir / "assets").mkdir(parents=True, exist_ok=True)

        manifest = workflow.manifest_json
        (pkg_dir / "workflow.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (pkg_dir / "README.md").write_text(
            f"# {workflow.name}\n\n"
            f"- **ID**: `{workflow.slug}`\n"
            f"- **Version**: `{workflow.current_version}`\n"
            f"- **Author**: {workflow.author}\n"
            f"- **Permissions**: {', '.join(manifest.get('permissions', []))}\n\n"
            f"## Description\n\n{workflow.description}\n",
            encoding="utf-8",
        )
        (pkg_dir / "prompts" / "classify.txt").write_text(
            manifest.get("prompt_template", ""), encoding="utf-8"
        )
        (pkg_dir / "configuration" / "defaults.json").write_text(
            json.dumps(
                {
                    "input_schema": manifest.get("input_schema", {}),
                    "validation_rules": manifest.get("validation_rules", {}),
                    "categories": manifest.get("categories", []),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (pkg_dir / "tests" / "test_workflow.py").write_text(
            f'"""Declarative test specification for {workflow.slug}."""\n'
            f"EXPECTED_TESTS = {json.dumps(manifest.get('test_definitions', []), indent=4)}\n",
            encoding="utf-8",
        )
        return pkg_dir

    @staticmethod
    def export_package(db: Session, workflow: Workflow) -> WorkflowPackage:
        """Create a portable ZIP package + SHA-256 checksum file and record it in DB."""
        settings = get_settings()
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = WorkflowPackager.write_package_directory(workflow, Path(tmp))
            zip_filename = f"{workflow.slug}-{workflow.current_version}.zip"
            zip_path = settings.packages_dir / zip_filename

            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for file_path in sorted(pkg_dir.rglob("*")):
                    if file_path.is_file():
                        arcname = f"{workflow.slug}/{file_path.relative_to(pkg_dir).as_posix()}"
                        zf.write(file_path, arcname=arcname)

        checksum = compute_sha256(zip_path)
        (settings.packages_dir / f"{zip_filename}.sha256").write_text(
            f"{checksum}  {zip_filename}\n", encoding="utf-8"
        )

        pkg = WorkflowPackage(
            workflow_id=workflow.id,
            slug=workflow.slug,
            version=workflow.current_version,
            package_path=str(zip_path),
            sha256_checksum=checksum,
            source_type="local_export",
            verified=True,
            quarantined=False,
            verification_notes="Exported and checksummed locally.",
        )
        db.add(pkg)
        db.commit()
        db.refresh(pkg)
        return pkg

    @staticmethod
    def verify_zip_archive(
        zip_path: Path, expected_checksum: str | None = None
    ) -> tuple[bool, dict, str]:
        """Verify ZIP integrity, checksum, safe archive paths, and manifest safety without executing code."""
        if not zip_path.exists():
            return False, {}, f"Package archive not found: {zip_path}"

        actual_checksum = compute_sha256(zip_path)
        if expected_checksum and actual_checksum.lower() != expected_checksum.strip().lower():
            return (
                False,
                {"actual_checksum": actual_checksum, "expected_checksum": expected_checksum},
                f"SHA-256 checksum mismatch (expected {expected_checksum}, got {actual_checksum})",
            )

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = zf.namelist()
                manifest_entry = None
                for name in names:
                    # Reject zip-slip traversal
                    if name.startswith("/") or name.startswith("\\") or ".." in Path(name).parts:
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Zip-slip path traversal detected in archive entry '{name}'",
                        )
                    ext = Path(name).suffix.lower()
                    if ext in _FORBIDDEN_PACKAGE_EXTENSIONS:
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Executable payload '{name}' is forbidden inside Worklet packages",
                        )
                    if Path(name).name == "workflow.json":
                        manifest_entry = name

                if not manifest_entry:
                    return (
                        False,
                        {"actual_checksum": actual_checksum},
                        "Missing workflow.json inside package archive.",
                    )

                raw_bytes = zf.read(manifest_entry)
                raw_manifest = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            return (
                False,
                {"quarantine": True, "actual_checksum": actual_checksum},
                f"Corrupted or unreadable ZIP package: {exc}",
            )

        guard_res = SecurityGuard.inspect_manifest_dict(raw_manifest)
        if not guard_res.safe:
            return (
                False,
                {
                    "quarantine": guard_res.quarantine,
                    "actual_checksum": actual_checksum,
                    "manifest": raw_manifest,
                },
                "; ".join(guard_res.errors),
            )

        try:
            validated = WorkflowLoader.validate_manifest_dict(raw_manifest)
        except Exception as exc:
            return (
                False,
                {"quarantine": True, "actual_checksum": actual_checksum, "manifest": raw_manifest},
                str(exc),
            )

        return (
            True,
            {
                "actual_checksum": actual_checksum,
                "manifest": validated.model_dump(),
                "file_count": len(names),
            },
            "Package integrity, checksum, and manifest security verified.",
        )

    @staticmethod
    def import_zip_bytes(
        db: Session,
        zip_bytes: bytes,
        filename: str,
        *,
        expected_checksum: str | None = None,
        source_type: str = "local_import",
        source_url: str | None = None,
    ) -> tuple[Workflow, WorkflowPackage]:
        """Safely inspect, verify, quarantine if suspicious, or install a ZIP package."""
        settings = get_settings()
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name) or "package.zip"
        tmp_zip = settings.packages_dir / f"import_{safe_name}"
        tmp_zip.write_bytes(zip_bytes)

        ok, details, notes = WorkflowPackager.verify_zip_archive(
            tmp_zip, expected_checksum=expected_checksum
        )
        checksum = details.get("actual_checksum", compute_sha256(tmp_zip))

        if not ok:
            # Quarantine suspicious package instead of silently deleting or installing it
            quarantine_path = settings.quarantine_dir / f"quarantined_{checksum[:12]}_{safe_name}"
            shutil.move(str(tmp_zip), str(quarantine_path))
            raw_manifest = details.get("manifest") or {
                "id": f"quarantined-{checksum[:8]}",
                "name": f"Quarantined ({safe_name})",
                "version": "0.0.0",
                "description": notes,
                "permissions": [],
            }
            if isinstance(raw_manifest, dict) and raw_manifest.get("id"):
                wf = upsert_workflow_from_manifest(
                    db,
                    {
                        "schema_version": "1.0",
                        "id": str(raw_manifest.get("id", f"quarantined-{checksum[:8]}"))[:100],
                        "name": str(raw_manifest.get("name", safe_name))[:180],
                        "version": str(raw_manifest.get("version", "0.0.0")),
                        "description": f"QUARANTINED: {notes}",
                        "author": str(raw_manifest.get("author", "Unknown")),
                        "category": "Quarantined",
                        "template_type": "study_organizer",
                        "permissions": [],
                    },
                    is_quarantined=True,
                    quarantine_reason=notes,
                )
                pkg = WorkflowPackage(
                    workflow_id=wf.id,
                    slug=wf.slug,
                    version=wf.current_version,
                    package_path=str(quarantine_path),
                    sha256_checksum=checksum,
                    source_type=source_type,
                    source_url=source_url,
                    verified=False,
                    quarantined=True,
                    verification_notes=notes,
                )
                db.add(pkg)
                db.commit()
            raise PackageSecurityError(notes)

        manifest_dict = details["manifest"]
        slug = manifest_dict["id"]
        version = manifest_dict["version"]

        final_zip = settings.packages_dir / f"{slug}-{version}.zip"
        if tmp_zip != final_zip:
            shutil.move(str(tmp_zip), str(final_zip))

        # Extract non-executable workflow assets to installed_workflows/<slug>
        install_dir = settings.installed_workflows_dir / slug
        if install_dir.exists():
            shutil.rmtree(install_dir)
        install_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(final_zip, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                parts = Path(member.filename).parts
                rel = Path(*parts[1:]) if len(parts) > 1 else Path(parts[0])
                dest = (install_dir / rel).resolve()
                if not dest.is_relative_to(install_dir.resolve()):
                    raise PackageSecurityError("Archive extraction escaped target directory.")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(member.filename))

        wf = upsert_workflow_from_manifest(
            db,
            manifest_dict,
            is_builtin=False,
            is_quarantined=False,
            source_path=str(install_dir),
        )

        pkg = WorkflowPackage(
            workflow_id=wf.id,
            slug=slug,
            version=version,
            package_path=str(final_zip),
            sha256_checksum=checksum,
            source_type=source_type,
            source_url=source_url,
            verified=True,
            quarantined=False,
            verification_notes=notes,
        )
        db.add(pkg)
        db.commit()
        db.refresh(wf)
        db.refresh(pkg)
        return wf, pkg

    @staticmethod
    def install_from_github(db: Session, url: str) -> tuple[Workflow, WorkflowPackage]:
        """Install a workflow package from a trusted GitHub .zip release URL or GitHub repository URL."""
        parsed = urlparse(url.strip())
        if parsed.scheme != "https" or parsed.netloc.lower() not in {
            "github.com",
            "codeload.github.com",
            "raw.githubusercontent.com",
        }:
            raise PackageSecurityError(
                "Only HTTPS GitHub URLs (github.com / codeload.github.com / raw.githubusercontent.com) are allowed."
            )

        download_url = url.strip()
        filename = Path(parsed.path).name or "github-workflow.zip"

        # Convert standard repo URL https://github.com/owner/repo into archive zip URL
        path_parts = [p for p in parsed.path.strip("/").split("/") if p]
        if parsed.netloc.lower() == "github.com" and len(path_parts) == 2:
            owner, repo = path_parts[0], path_parts[1].removesuffix(".git")
            download_url = f"https://github.com/{owner}/{repo}/archive/refs/heads/main.zip"
            filename = f"{repo}-main.zip"

        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.get(download_url)
            if resp.status_code == 404 and "/refs/heads/main.zip" in download_url:
                download_url = download_url.replace("/refs/heads/main.zip", "/refs/heads/master.zip")
                resp = client.get(download_url)
            resp.raise_for_status()
            zip_bytes = resp.content

        # Check if archive is a zip; if so import it cleanly
        if not zipfile.is_zipfile(io.BytesIO(zip_bytes)):
            raise PackageSecurityError("Downloaded GitHub resource is not a valid ZIP package.")

        return WorkflowPackager.import_zip_bytes(
            db,
            zip_bytes,
            filename,
            source_type="github",
            source_url=url.strip(),
        )
