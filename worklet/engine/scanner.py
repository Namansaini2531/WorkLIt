"""Safe workspace file scanner and document content extractor."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from worklet.config import get_settings
from worklet.engine.guard import SecurityGuard
from worklet.engine.sandbox import WorkspaceSandbox

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".rst",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".sql",
    ".sh",
    ".ps1",
}
IGNORED_DIRS = {
    ".git",
    ".svn",
    ".hg",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
    ".worklet_backups",
}


@dataclass
class ScannedFile:
    filename: str
    relpath: str
    extension: str
    size_bytes: int
    modified_at: str
    kind: str  # pdf, docx, text, image, other
    extracted_text: str = ""
    metadata: dict = field(default_factory=dict)
    security_flags: list[str] = field(default_factory=list)
    extraction_error: str | None = None


@dataclass
class ScanResult:
    workspace_root: str
    files: list[ScannedFile]
    total_scanned: int
    skipped_files: list[dict]
    security_warnings: list[str]
    directory_tree: list[str]


def _extract_pdf(path: Path, max_chars: int) -> tuple[str, dict, str | None]:
    try:
        import pymupdf

        doc = pymupdf.open(str(path))
        chunks: list[str] = []
        total = 0
        page_count = len(doc)
        for page in doc:
            text = page.get_text("text") or ""
            if text:
                remaining = max_chars - total
                if remaining <= 0:
                    break
                chunks.append(text[:remaining])
                total += len(chunks[-1])
        meta = {"page_count": page_count, "format": "PDF"}
        doc.close()
        return "\n".join(chunks).strip(), meta, None
    except Exception as exc:
        return "", {"format": "PDF"}, f"PDF extraction failed: {exc}"


def _extract_docx(path: Path, max_chars: int) -> tuple[str, dict, str | None]:
    try:
        import docx  # python-docx

        document = docx.Document(str(path))
        paragraphs = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]
        text = "\n".join(paragraphs)[:max_chars]
        meta = {"paragraph_count": len(paragraphs), "format": "DOCX"}
        return text, meta, None
    except Exception as exc:
        return "", {"format": "DOCX"}, f"DOCX extraction failed: {exc}"


def _extract_text(path: Path, max_chars: int) -> tuple[str, dict, str | None]:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            text = f.read(max_chars)
        return text.strip(), {"format": path.suffix.lstrip(".").upper() or "TEXT"}, None
    except Exception as exc:
        return "", {"format": "TEXT"}, f"Text extraction failed: {exc}"


def _extract_image_metadata(path: Path) -> tuple[str, dict, str | None]:
    """Extract safe metadata for images without executing external decoders."""
    stat = path.stat()
    meta = {
        "format": path.suffix.lstrip(".").upper(),
        "size_bytes": stat.st_size,
        "classification_mode": "metadata",
    }
    return f"Image file: {path.name} ({meta['format']}, {stat.st_size} bytes)", meta, None


class WorkspaceScanner:
    """Scans a sandboxed workspace directory safely without modifying files."""

    def __init__(
        self,
        sandbox: WorkspaceSandbox,
        *,
        supported_extensions: list[str] | None = None,
        max_file_size_mb: int | None = None,
        max_extract_chars: int | None = None,
        max_files: int | None = None,
        recursive: bool = False,
    ) -> None:
        settings = get_settings()
        self.sandbox = sandbox
        self.supported_extensions = (
            {e.lower() for e in supported_extensions} if supported_extensions else None
        )
        self.max_file_size_bytes = (max_file_size_mb or settings.worklet_max_file_size_mb) * 1024 * 1024
        self.max_extract_chars = max_extract_chars or settings.worklet_max_extract_chars
        self.max_files = max_files or settings.worklet_max_files_per_scan
        self.recursive = recursive

    def scan(self) -> ScanResult:
        """Scan files inside the sandboxed workspace."""
        files: list[ScannedFile] = []
        skipped: list[dict] = []
        warnings: list[str] = []
        tree: list[str] = []

        root = self.sandbox.root

        if self.recursive:
            iterator = self._iter_recursive(root, tree)
        else:
            iterator = self._iter_top_level(root, tree)

        for entry in iterator:
            if len(files) >= self.max_files:
                skipped.append({"name": entry.name, "reason": f"Reached max_files limit ({self.max_files})"})
                continue

            if entry.is_symlink():
                target = entry.resolve()
                if not target.is_relative_to(root):
                    msg = f"Skipped symlink escaping workspace: {entry.name}"
                    warnings.append(msg)
                    skipped.append({"name": entry.name, "reason": msg})
                    continue

            ext = entry.suffix.lower()
            if self.supported_extensions is not None and ext not in self.supported_extensions:
                skipped.append({"name": entry.name, "reason": f"Unsupported extension '{ext or 'none'}'"})
                continue

            try:
                stat = entry.stat()
            except OSError as exc:
                skipped.append({"name": entry.name, "reason": f"Stat failed: {exc}"})
                continue

            if stat.st_size > self.max_file_size_bytes:
                skipped.append(
                    {
                        "name": entry.name,
                        "reason": f"File exceeds size limit ({stat.st_size} bytes)",
                    }
                )
                continue

            relpath = self.sandbox.to_relpath(entry)
            modified_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()

            kind = "other"
            extracted = ""
            meta: dict = {}
            err: str | None = None

            if ext == ".pdf":
                kind = "pdf"
                extracted, meta, err = _extract_pdf(entry, self.max_extract_chars)
            elif ext == ".docx":
                kind = "docx"
                extracted, meta, err = _extract_docx(entry, self.max_extract_chars)
            elif ext in IMAGE_EXTENSIONS:
                kind = "image"
                extracted, meta, err = _extract_image_metadata(entry)
            elif ext in TEXT_EXTENSIONS:
                kind = "text"
                extracted, meta, err = _extract_text(entry, self.max_extract_chars)
            else:
                extracted = f"File: {entry.name} ({stat.st_size} bytes)"
                meta = {"format": ext.lstrip(".").upper() or "BINARY"}

            flags = SecurityGuard.inspect_document_text(relpath, extracted)
            warnings.extend(flags)

            files.append(
                ScannedFile(
                    filename=entry.name,
                    relpath=relpath,
                    extension=ext,
                    size_bytes=stat.st_size,
                    modified_at=modified_at,
                    kind=kind,
                    extracted_text=extracted,
                    metadata=meta,
                    security_flags=flags,
                    extraction_error=err,
                )
            )

        return ScanResult(
            workspace_root=str(root),
            files=files,
            total_scanned=len(files),
            skipped_files=skipped,
            security_warnings=warnings,
            directory_tree=tree[:200],
        )

    def _iter_top_level(self, root: Path, tree: list[str]):
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith(".") or entry.name in IGNORED_DIRS:
                continue
            if entry.is_dir():
                tree.append(f"{entry.name}/")
                continue
            if entry.is_file():
                tree.append(entry.name)
                yield entry

    def _iter_recursive(self, root: Path, tree: list[str]):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(
                d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")
            )
            rel_dir = Path(dirpath).relative_to(root)
            if str(rel_dir) != ".":
                tree.append(f"{rel_dir.as_posix()}/")
            for fname in sorted(filenames):
                if fname.startswith("."):
                    continue
                p = Path(dirpath) / fname
                rel = p.relative_to(root).as_posix()
                tree.append(rel)
                yield p
