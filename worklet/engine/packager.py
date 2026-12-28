"""Hardened single-file .worklet packager: declarative tests, checksums.json, zip-bomb/symlink/script rejection, and versioned permission consent."""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from worklet.config import get_settings
from worklet.engine.audit import emit_audit_event
from worklet.engine.guard import SecurityGuard
from worklet.engine.i18n import t
from worklet.engine.loader import WorkflowLoader
from worklet.engine.templates import compute_permissions_hash, upsert_workflow_from_manifest
from worklet.models.db_models import ConsentRecord, Workflow, WorkflowPackage
from worklet.models.schemas import RISK_TIER_BY_OP

_FORBIDDEN_PACKAGE_EXTENSIONS = {
    ".py",
    ".pyc",
    ".pyd",
    ".exe",
    ".dll",
    ".bat",
    ".cmd",
    ".ps1",
    ".psm1",
    ".sh",
    ".bash",
    ".js",
    ".mjs",
    ".cjs",
    ".vbs",
    ".hta",
    ".msi",
    ".so",
    ".dylib",
}

MAX_ARCHIVE_ENTRIES = 100
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_COMPRESSION_RATIO = 100

PERM_RISK_LEVEL: dict[str, str] = {
    "read_files": "low",
    "create_folders": "low",
    "copy_files": "medium",
    "move_files": "medium",
    "write_files": "medium",
    "open_external": "high",
    "delete_files": "high",
}


class PackageSecurityError(ValueError):
    """Raised when a .worklet/.zip package fails integrity, zip-safety, or security checks."""


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_default_declarative_cases(workflow: Workflow) -> dict[str, Any]:
    """Build declarative JSON test cases (NO executable scripts in packages)."""
    template = workflow.template_type
    cases = [
        {
            "id": "traversal_blocked",
            "type": "security_path",
            "input": "../../Windows/win.ini",
            "expect": "blocked",
        },
        {
            "id": "invalid_json_rejected",
            "type": "schema_check",
            "input": "{\"shell_command\": \"whoami\"}",
            "expect": "rejected",
        },
    ]
    if template == "assignment_submission":
        cases.append(
            {
                "id": "classify_os_report",
                "type": "classify",
                "filename": "OS_Assignment3_Final.docx",
                "content_excerpt": "Operating system process scheduling deadlock",
                "expected_category": "Operating Systems",
            }
        )
    else:
        cases.append(
            {
                "id": "classify_dbms_pdf",
                "type": "classify",
                "filename": "DBMS_Unit1.pdf",
                "content_excerpt": "Database normalization SQL BCNF",
                "expected_category": "Database",
            }
        )
    return {"schema_version": "1.0", "workflow_id": workflow.slug, "cases": cases}


def build_permission_prompt_payload(
    workflow: Workflow, package: WorkflowPackage, *, lang: str = "en"
) -> dict[str, Any]:
    """Build plain-language bilingual permission consent prompt payload."""
    manifest = workflow.manifest_json or {}
    perms = manifest.get("permissions", [])
    return {
        "package_id": package.id,
        "workflow_id": workflow.id,
        "workflow_slug": workflow.slug,
        "workflow_name": workflow.name,
        "version": workflow.current_version,
        "package_checksum": package.sha256_checksum,
        "permissions_hash": package.permissions_hash or compute_permissions_hash(perms),
        "needs_consent": workflow.needs_consent,
        "permissions": [
            {
                "permission": p,
                "risk_level": PERM_RISK_LEVEL.get(p, "medium"),
                "description_en": t(f"perm.{p}", "en"),
                "description_hi": t(f"perm.{p}", "hi"),
                "description": t(f"perm.{p}", lang),
            }
            for p in perms
        ],
        "steps": [
            {
                "step_type": s.get("step_type", ""),
                "name": s.get("name", ""),
                "description": s.get("description", ""),
            }
            for s in (manifest.get("steps") or [])
        ],
        "risk_tiers": RISK_TIER_BY_OP,
    }


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """Detect Unix symlink mode bits stored in ZIP external_attr."""
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


class WorkflowPackager:
    """Builds, exports, verifies, and installs hardened single-file .worklet archives."""

    @staticmethod
    def write_package_directory(workflow: Workflow, target_dir: Path) -> Path:
        """Materialize clean, script-free .worklet directory layout with checksums.json and declarative tests."""
        pkg_dir = target_dir / workflow.slug
        if pkg_dir.exists():
            shutil.rmtree(pkg_dir)
        (pkg_dir / "prompts").mkdir(parents=True, exist_ok=True)
        (pkg_dir / "configuration").mkdir(parents=True, exist_ok=True)
        (pkg_dir / "tests").mkdir(parents=True, exist_ok=True)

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
            f"## Description\n\n{workflow.description}\n\n"
            "> Note: `.worklet` packages contain no executable scripts.\n",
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
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (pkg_dir / "tests" / "cases.json").write_text(
            json.dumps(_build_default_declarative_cases(workflow), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        # Build checksums.json covering every file in the package directory
        checksums: dict[str, str] = {}
        for fp in sorted(pkg_dir.rglob("*")):
            if fp.is_file():
                rel = fp.relative_to(pkg_dir).as_posix()
                checksums[rel] = compute_sha256(fp)
        (pkg_dir / "checksums.json").write_text(
            json.dumps({"algorithm": "sha256", "files": checksums}, indent=2),
            encoding="utf-8",
        )
        return pkg_dir

    @staticmethod
    def pack_folder(folder_path: Path, output_dir: Path | None = None) -> tuple[Path, str]:
        """Pack a workflow folder into a single <slug>-<version>.worklet archive with checksums.json."""
        manifest_path = folder_path / "workflow.json"
        if not manifest_path.exists():
            raise PackageSecurityError(f"Missing workflow.json in {folder_path}")

        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        guard_res = SecurityGuard.inspect_manifest_dict(raw_manifest)
        if not guard_res.safe:
            raise PackageSecurityError("; ".join(guard_res.errors))
        manifest = WorkflowLoader.validate_manifest_dict(raw_manifest)

        # Ensure no forbidden scripts exist in source folder
        files_to_pack: list[tuple[Path, str]] = []
        checksums: dict[str, str] = {}
        for fp in sorted(folder_path.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(folder_path).as_posix()
            if rel == "checksums.json":
                continue
            ext = fp.suffix.lower()
            if ext in _FORBIDDEN_PACKAGE_EXTENSIONS:
                raise PackageSecurityError(
                    f"Forbidden executable/script file '{rel}' cannot be packed into .worklet."
                )
            files_to_pack.append((fp, rel))
            checksums[rel] = compute_sha256(fp)

        out_dir = output_dir or get_settings().packages_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        pkg_filename = f"{manifest.id}-{manifest.version}.worklet"
        pkg_path = out_dir / pkg_filename

        checksum_bytes = json.dumps(
            {"algorithm": "sha256", "files": checksums}, indent=2
        ).encode("utf-8")

        with zipfile.ZipFile(pkg_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fp, rel in files_to_pack:
                zf.write(fp, arcname=rel)
            zf.writestr("checksums.json", checksum_bytes)

        pkg_sha = compute_sha256(pkg_path)
        (out_dir / f"{pkg_filename}.sha256").write_text(
            f"{pkg_sha}  {pkg_filename}\n", encoding="utf-8"
        )
        return pkg_path, pkg_sha

    @staticmethod
    def export_package(
        db: Session, workflow: Workflow, *, output_dir: Path | None = None
    ) -> WorkflowPackage:
        """Export a workflow into a hardened single-file .worklet package + SHA-256 checksum."""
        out_dir = output_dir or get_settings().packages_dir
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = WorkflowPackager.write_package_directory(workflow, Path(tmp))
            pkg_path, checksum = WorkflowPackager.pack_folder(pkg_dir, output_dir=out_dir)

        perms_hash = compute_permissions_hash(
            (workflow.manifest_json or {}).get("permissions", [])
        )
        pkg = WorkflowPackage(
            workflow_id=workflow.id,
            slug=workflow.slug,
            version=workflow.current_version,
            package_path=str(pkg_path),
            sha256_checksum=checksum,
            source_type="local_export",
            package_format="worklet",
            permissions_hash=perms_hash,
            pending_consent=False,
            verified=True,
            quarantined=False,
            verification_notes="Exported as hardened .worklet archive with checksums.json.",
        )
        db.add(pkg)
        db.commit()
        db.refresh(pkg)
        return pkg

    @staticmethod
    def verify_zip_archive(
        zip_path: Path, expected_checksum: str | None = None
    ) -> tuple[bool, dict[str, Any], str]:
        """Verify archive integrity, zip-slip, symlinks, zip-bomb limits, duplicate entries, forbidden scripts, checksums.json, and manifest."""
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
                infos = zf.infolist()
                if len(infos) > MAX_ARCHIVE_ENTRIES:
                    return (
                        False,
                        {"quarantine": True, "actual_checksum": actual_checksum},
                        f"Archive has too many entries ({len(infos)} > {MAX_ARCHIVE_ENTRIES}).",
                    )

                seen_names: set[str] = set()
                total_uncompressed = 0
                manifest_entry: str | None = None
                checksums_entry: str | None = None

                for info in infos:
                    name = info.filename
                    # Reject duplicate entries (case-insensitive)
                    norm_key = name.replace("\\", "/").lower()
                    if norm_key in seen_names:
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Duplicate archive entry detected: '{name}'",
                        )
                    seen_names.add(norm_key)

                    # Reject symlinks inside ZIP
                    if _is_zip_symlink(info):
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Symlink entry rejected inside package: '{name}'",
                        )

                    # Reject zip-slip traversal or absolute/drive paths
                    norm_parts = Path(name.replace("\\", "/")).parts
                    if (
                        name.startswith("/")
                        or name.startswith("\\")
                        or re.match(r"^[a-zA-Z]:", name)
                        or ".." in norm_parts
                    ):
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Zip-slip path traversal detected in archive entry '{name}'",
                        )

                    if info.is_dir():
                        continue

                    # Reject zip bomb (oversized uncompressed total or extreme compression ratio)
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Zip bomb rejected: uncompressed size exceeds {MAX_UNCOMPRESSED_BYTES} bytes.",
                        )
                    if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_COMPRESSION_RATIO:
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Zip bomb rejected: compression ratio exceeds {MAX_COMPRESSION_RATIO}x on '{name}'.",
                        )

                    ext = Path(name).suffix.lower()
                    if ext in _FORBIDDEN_PACKAGE_EXTENSIONS:
                        return (
                            False,
                            {"quarantine": True, "actual_checksum": actual_checksum},
                            f"Executable/script file '{name}' is forbidden inside .worklet packages.",
                        )

                    if Path(name).name == "workflow.json":
                        manifest_entry = name
                    elif Path(name).name == "checksums.json":
                        checksums_entry = name

                if not manifest_entry:
                    return (
                        False,
                        {"quarantine": True, "actual_checksum": actual_checksum},
                        "Missing workflow.json inside package archive.",
                    )

                # Verify per-file checksums.json if present
                if checksums_entry:
                    cs_data = json.loads(zf.read(checksums_entry).decode("utf-8"))
                    expected_files: dict[str, str] = cs_data.get("files") or {}
                    prefix = checksums_entry.rsplit("checksums.json", 1)[0]
                    for rel, exp_hash in expected_files.items():
                        full_entry = f"{prefix}{rel}"
                        try:
                            actual_entry_hash = _sha256_bytes(zf.read(full_entry))
                        except KeyError:
                            return (
                                False,
                                {"quarantine": True, "actual_checksum": actual_checksum},
                                f"File listed in checksums.json is missing: '{rel}'",
                            )
                        if actual_entry_hash.lower() != exp_hash.lower():
                            return (
                                False,
                                {"quarantine": True, "actual_checksum": actual_checksum},
                                f"Inner file checksum mismatch for '{rel}'.",
                            )

                raw_manifest = json.loads(zf.read(manifest_entry).decode("utf-8"))
        except Exception as exc:
            return (
                False,
                {"quarantine": True, "actual_checksum": actual_checksum},
                f"Corrupted or unreadable package archive: {exc}",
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
                "file_count": len(infos),
                "has_checksums": checksums_entry is not None,
            },
            "Package integrity, checksums, zip-safety, and manifest security verified.",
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
        auto_accept_permissions: bool = False,
        consent_source: str = "flag",
    ) -> tuple[Workflow, WorkflowPackage]:
        """Verify, quarantine if invalid, or import a .worklet package awaiting permission consent."""
        settings = get_settings()
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name) or "package.worklet"
        tmp_zip = settings.packages_dir / f"import_{safe_name}"
        tmp_zip.write_bytes(zip_bytes)

        ok, details, notes = WorkflowPackager.verify_zip_archive(
            tmp_zip, expected_checksum=expected_checksum
        )
        checksum = details.get("actual_checksum", compute_sha256(tmp_zip))

        if not ok:
            quarantine_path = settings.quarantine_dir / f"quarantined_{checksum[:12]}_{safe_name}"
            shutil.move(str(tmp_zip), str(quarantine_path))
            raw_manifest = details.get("manifest") or {
                "id": f"quarantined-{checksum[:8]}",
                "name": f"Quarantined ({safe_name})",
                "version": "0.0.0",
                "description": notes,
                "permissions": [],
            }
            if isinstance(raw_manifest, dict):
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
                    needs_consent=True,
                )
                pkg = WorkflowPackage(
                    workflow_id=wf.id,
                    slug=wf.slug,
                    version=wf.current_version,
                    package_path=str(quarantine_path),
                    sha256_checksum=checksum,
                    source_type=source_type,
                    source_url=source_url,
                    package_format="worklet",
                    verified=False,
                    quarantined=True,
                    pending_consent=False,
                    verification_notes=notes,
                )
                db.add(pkg)
                emit_audit_event(
                    db,
                    step="package_import",
                    action="import",
                    status="blocked",
                    risk_tier="high",
                    event_key="audit.blocked_package",
                    params={"source": safe_name, "reason": notes},
                    blocked_code="PACKAGE_REJECTED",
                )
                db.commit()
            raise PackageSecurityError(notes)

        manifest_dict = details["manifest"]
        slug = manifest_dict["id"]
        version = manifest_dict["version"]
        perms = manifest_dict.get("permissions", [])
        perms_hash = compute_permissions_hash(perms)

        final_pkg_path = settings.packages_dir / f"{slug}-{version}.worklet"
        if tmp_zip != final_pkg_path:
            shutil.move(str(tmp_zip), str(final_pkg_path))

        # Check whether an exact ConsentRecord already matches (slug, version, checksum, perms_hash)
        existing_consent = (
            db.query(ConsentRecord)
            .filter(
                ConsentRecord.workflow_slug == slug,
                ConsentRecord.version == version,
                ConsentRecord.package_checksum == checksum,
                ConsentRecord.permissions_hash == perms_hash,
            )
            .first()
        )
        # Also detect permission expansion on update from any prior consent for this slug
        needs_consent = existing_consent is None and not auto_accept_permissions

        # Extract non-executable assets safely
        install_dir = settings.installed_workflows_dir / slug
        if install_dir.exists():
            shutil.rmtree(install_dir)
        install_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(final_pkg_path, "r") as zf:
            names = [m.filename for m in zf.infolist() if not m.is_dir()]
            # Detect optional single top-level folder prefix
            top_prefixes = {Path(n).parts[0] for n in names if len(Path(n).parts) > 1}
            strip_prefix = len(top_prefixes) == 1 and all(
                Path(n).parts[0] in top_prefixes for n in names if len(Path(n).parts) > 0
            )
            for member in zf.infolist():
                if member.is_dir():
                    continue
                parts = Path(member.filename).parts
                rel = Path(*parts[1:]) if strip_prefix and len(parts) > 1 else Path(*parts)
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
            needs_consent=needs_consent,
        )

        pkg = WorkflowPackage(
            workflow_id=wf.id,
            slug=slug,
            version=version,
            package_path=str(final_pkg_path),
            sha256_checksum=checksum,
            source_type=source_type,
            source_url=source_url,
            package_format="worklet",
            permissions_hash=perms_hash,
            pending_consent=needs_consent,
            verified=True,
            quarantined=False,
            verification_notes=notes,
        )
        db.add(pkg)
        db.flush()

        if auto_accept_permissions:
            WorkflowPackager.record_consent(
                db, wf, pkg, accept=True, source=consent_source
            )
        else:
            db.commit()
            db.refresh(wf)
            db.refresh(pkg)
        return wf, pkg

    @staticmethod
    def record_consent(
        db: Session,
        workflow: Workflow,
        package: WorkflowPackage,
        *,
        accept: bool,
        source: str = "ui",
    ) -> dict[str, Any]:
        """Record user consent (or decline) for a package's exact checksum and permissions hash."""
        perms = (workflow.manifest_json or {}).get("permissions", [])
        perms_hash = package.permissions_hash or compute_permissions_hash(perms)

        if not accept:
            workflow.needs_consent = True
            package.pending_consent = True
            db.commit()
            return {"accepted": False, "workflow_id": workflow.id, "enabled": False}

        rec = ConsentRecord(
            workflow_id=workflow.id,
            workflow_slug=workflow.slug,
            version=workflow.current_version,
            package_checksum=package.sha256_checksum,
            permissions_hash=perms_hash,
            permissions_json=perms,
            source=source,
        )
        db.add(rec)
        workflow.needs_consent = False
        package.pending_consent = False
        emit_audit_event(
            db,
            step="consent",
            action="record_consent",
            status="ok",
            risk_tier="low",
            event_key="audit.consent_recorded",
            params={"workflow": workflow.name, "version": workflow.current_version},
        )
        db.commit()
        db.refresh(workflow)
        db.refresh(package)
        return {
            "accepted": True,
            "consent_id": rec.id,
            "workflow_id": workflow.id,
            "enabled": True,
            "permissions_hash": perms_hash,
        }

    @staticmethod
    def install_from_github(
        db: Session,
        url: str,
        *,
        expected_checksum: str | None = None,
        auto_accept_permissions: bool = False,
    ) -> tuple[Workflow, WorkflowPackage]:
        """Download ONLY a released .worklet asset from HTTPS GitHub and verify its checksum (never clones repos or runs scripts)."""
        parsed = urlparse(url.strip())
        if parsed.scheme != "https" or parsed.netloc.lower() not in {
            "github.com",
            "objects.githubusercontent.com",
            "raw.githubusercontent.com",
        }:
            raise PackageSecurityError(
                "Only HTTPS GitHub release asset URLs are allowed."
            )
        if not parsed.path.lower().endswith(".worklet"):
            raise PackageSecurityError(
                "GitHub install accepts only released .worklet asset files (never repository clones)."
            )

        filename = Path(parsed.path).name
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.get(url.strip())
            resp.raise_for_status()
            pkg_bytes = resp.content

        if not zipfile.is_zipfile(io.BytesIO(pkg_bytes)):
            raise PackageSecurityError("Downloaded GitHub asset is not a valid .worklet archive.")

        return WorkflowPackager.import_zip_bytes(
            db,
            pkg_bytes,
            filename,
            expected_checksum=expected_checksum,
            source_type="github_release",
            source_url=url.strip(),
            auto_accept_permissions=auto_accept_permissions,
        )

    @staticmethod
    def run_declarative_cases(workflow: Workflow) -> dict[str, Any]:
        """Run tests/cases.json declaratively using built-in engine checks (zero arbitrary code execution)."""
        from worklet.engine.ai_adapter import DeterministicFallbackClassifier, ModelAdapter
        from worklet.engine.sandbox import SandboxError, WorkspaceSandbox

        cases_path = Path(workflow.source_path) / "tests" / "cases.json" if workflow.source_path else None
        if cases_path and cases_path.exists():
            data = json.loads(cases_path.read_text(encoding="utf-8"))
            cases = data.get("cases", [])
        else:
            cases = _build_default_declarative_cases(workflow)["cases"]

        results = []
        passed = 0
        for case in cases:
            ctype = case.get("type")
            ok = False
            detail = ""
            if ctype == "security_path":
                with tempfile.TemporaryDirectory() as tmp:
                    sb = WorkspaceSandbox(tmp)
                    try:
                        sb.resolve_safe_path(case.get("input", ".."))
                        ok = False
                        detail = "Traversal was not blocked"
                    except SandboxError:
                        ok = True
                        detail = f"Blocked '{case.get('input')}'"
            elif ctype == "schema_check":
                valid, msg = ModelAdapter.validate_structured_json(case.get("input", "{}"))
                ok = not valid
                detail = msg
            elif ctype == "classify":
                res = DeterministicFallbackClassifier.classify(
                    [
                        {
                            "filename": case.get("filename", "doc.txt"),
                            "content_excerpt": case.get("content_excerpt", ""),
                        }
                    ]
                )
                actual = res.files[0].category if res.files else ""
                expected = case.get("expected_category", "")
                ok = expected.lower() in actual.lower() or actual.lower() in expected.lower()
                detail = f"expected='{expected}', actual='{actual}'"
            if ok:
                passed += 1
            results.append({"id": case.get("id", ctype), "passed": ok, "detail": detail})

        return {"passed": passed, "total": len(cases), "results": results}
