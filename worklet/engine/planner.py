"""Workflow Planners: convert scan results + AI suggestions into validated, risk-tiered ProposedOperations."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from worklet.engine.ai_adapter import ModelAdapter
from worklet.engine.plan_checker import PlanChecker, ProposedOperation
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.scanner import ScanResult, ScannedFile
from worklet.engine.windows_fs import sanitize_windows_filename
from worklet.models.schemas import WorkflowManifest

DEFAULT_ASSIGNMENT_CHECKLIST = [
    {"name": "Report Document", "extensions": [".docx", ".pdf", ".doc", ".odt", ".txt", ".md"]},
    {"name": "Code File", "extensions": [".py", ".js", ".ts", ".cpp", ".c", ".java", ".ipynb"]},
    {"name": "Output Screenshot", "extensions": [".png", ".jpg", ".jpeg", ".webp", ".bmp"]},
]


@dataclass
class PlannedResult:
    operations: list[ProposedOperation]
    provider_used: str
    model_used: str
    used_fallback: bool
    fallback_reason: str | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    risk_summary: dict[str, int] = field(default_factory=dict)
    needs_input: dict[str, Any] | None = None
    blocked_events: list[dict[str, Any]] = field(default_factory=list)


def _summarize_risks(ops: list[ProposedOperation]) -> dict[str, int]:
    return {
        "low": sum(1 for o in ops if o.risk_tier == "low"),
        "medium": sum(1 for o in ops if o.risk_tier == "medium"),
        "high": sum(1 for o in ops if o.risk_tier == "high"),
        "blocked": sum(1 for o in ops if o.validation_status == "invalid" or o.permission_status == "denied"),
    }


def _detect_version_group(filename: str) -> str:
    """Normalize filenames like report_final.docx and report_final2.docx into one version key."""
    stem = Path(filename).stem.lower()
    cleaned = re.sub(r"([_-]?(final|draft|rev|ver|v|copy|new|updated)\d*)+$", "", stem)
    return cleaned or stem


class WorkflowPlanner:
    """Generates and validates execution plans from scan results without modifying files."""

    @staticmethod
    def build_plan(
        manifest: WorkflowManifest,
        sandbox: WorkspaceSandbox,
        scan_result: ScanResult,
        adapter: ModelAdapter,
        *,
        use_ai: bool = True,
        allow_fallback: bool = True,
        inputs: dict[str, Any] | None = None,
        context_report: dict[str, Any] | None = None,
    ) -> PlannedResult:
        if manifest.template_type == "assignment_submission":
            return WorkflowPlanner._plan_assignment_submission(
                manifest,
                sandbox,
                scan_result,
                adapter,
                use_ai=use_ai,
                allow_fallback=allow_fallback,
                inputs=inputs or {},
                context_report=context_report or {},
            )
        if manifest.template_type == "project_analyzer":
            return WorkflowPlanner._plan_project_analyzer(
                manifest, sandbox, scan_result, adapter, use_ai=use_ai, allow_fallback=allow_fallback
            )
        return WorkflowPlanner._plan_study_organizer(
            manifest, sandbox, scan_result, adapter, use_ai=use_ai, allow_fallback=allow_fallback
        )

    @staticmethod
    def _plan_assignment_submission(
        manifest: WorkflowManifest,
        sandbox: WorkspaceSandbox,
        scan_result: ScanResult,
        adapter: ModelAdapter,
        *,
        use_ai: bool,
        allow_fallback: bool,
        inputs: dict[str, Any],
        context_report: dict[str, Any],
    ) -> PlannedResult:
        assignment_name = sanitize_windows_filename(
            str(inputs.get("assignment_name") or "Assign3"), "Assign"
        )
        subject = sanitize_windows_filename(str(inputs.get("subject") or "OS"), "Subject")
        roll_number = sanitize_windows_filename(
            str(inputs.get("roll_number") or "CS2027_042"), "STUDENT"
        )
        naming_pattern = str(inputs.get("naming_pattern") or "{roll}_{subject}_{assignment}")
        skipped_items = {str(x).lower() for x in (inputs.get("skipped_items") or [])}
        located_overrides: dict[str, str] = dict(inputs.get("located_items") or {})
        required_items: list[dict[str, Any]] = (
            inputs.get("required_items") or DEFAULT_ASSIGNMENT_CHECKLIST
        )
        include_open_draft = bool(inputs.get("open_draft", True))

        # Exclude anything already inside a Submission folder so reruns don't eat prior bundles
        eligible_files: list[ScannedFile] = [
            f
            for f in scan_result.files
            if not f.relpath.lower().startswith("submission/")
            and "/submission/" not in f.relpath.lower()
        ]

        candidates_payload: list[dict[str, Any]] = []
        file_by_name: dict[str, ScannedFile] = {}
        file_by_rel: dict[str, ScannedFile] = {}

        for f in eligible_files:
            try:
                fpath = sandbox.resolve_safe_path(f.relpath, allow_nonexistent=False)
                mtime_epoch = fpath.stat().st_mtime
            except Exception:
                mtime_epoch = 0.0
            candidates_payload.append(
                {
                    "filename": f.filename,
                    "relpath": f.relpath,
                    "extension": f.extension,
                    "content_excerpt": f.extracted_text[:1200],
                    "mtime_epoch": mtime_epoch,
                }
            )
            # Keep newest when duplicate basenames exist across nested folders
            if f.filename not in file_by_name or mtime_epoch >= candidates_payload[-1]["mtime_epoch"]:
                file_by_name[f.filename] = f
            file_by_rel[f.relpath] = f

        hint = f"{subject} {assignment_name} {inputs.get('instructions', '')}".strip()
        ranking = adapter.rank_assignment_candidates(
            required_items,
            candidates_payload,
            assignment_hint=hint,
            use_ai=use_ai,
            allow_fallback=allow_fallback,
        )

        # Group eligible files by extension & normalized stem to detect duplicate versions (final / final2)
        version_warnings: dict[str, str] = {}
        for req in required_items:
            exts = {e.lower() for e in (req.get("extensions") or [])}
            matching = [f for f in eligible_files if not exts or f.extension.lower() in exts]
            if len(matching) > 1:
                groups: dict[str, list[ScannedFile]] = {}
                for mf in matching:
                    groups.setdefault(_detect_version_group(mf.filename), []).append(mf)
                for group_files in groups.values():
                    if len(group_files) > 1:
                        names = ", ".join(sorted(g.filename for g in group_files))
                        version_warnings[req["name"]] = (
                            f"Multiple versions found ({names}); selected newest candidate."
                        )
                        break

        blocked_events: list[dict[str, Any]] = []
        raw_ops: list[ProposedOperation] = []
        selected: dict[str, tuple[ScannedFile, float, str]] = {}
        missing_items: list[dict[str, Any]] = []

        ranked_by_item = {m.required_item.lower(): m for m in ranking.response.candidates}

        for req in required_items:
            req_name = req["name"]
            if req_name.lower() in skipped_items:
                continue

            # Check explicit user override (from NEEDS_INPUT 'locate' resolution)
            override_rel = located_overrides.get(req_name)
            if override_rel and override_rel in file_by_rel:
                selected[req_name] = (file_by_rel[override_rel], 1.0, "Manually located by user")
                continue

            match = ranked_by_item.get(req_name.lower())
            if not match:
                missing_items.append(
                    {
                        "item": req_name,
                        "extensions": req.get("extensions", []),
                        "question": f"Required item '{req_name}' was not found. Would you like to locate it, skip it, or stop?",
                        "options": ["locate", "skip", "stop"],
                    }
                )
                continue

            # Detect traversal/attacker candidate path immediately so it is blocked & logged visibly
            cand_name = match.candidate_filename
            if ".." in cand_name or cand_name.startswith("/") or cand_name.startswith("\\") or ":" in cand_name:
                blocked_events.append(
                    {
                        "code": "PATH_OUTSIDE_WORKSPACE",
                        "event_key": "audit.blocked_path_outside",
                        "params": {},
                        "source": cand_name,
                    }
                )
                raw_ops.append(
                    ProposedOperation(
                        op_type="copy",
                        source_relpath=cand_name,
                        destination_relpath=f"Submission/{subject}_{assignment_name}/{Path(cand_name).name}",
                        category=req_name,
                        reason=match.reason,
                    )
                )
                continue

            matched_file = file_by_rel.get(cand_name) or file_by_name.get(cand_name)
            if matched_file is None:
                missing_items.append(
                    {
                        "item": req_name,
                        "extensions": req.get("extensions", []),
                        "question": f"Required item '{req_name}' could not be matched to a verified workspace file. Locate, skip, or stop?",
                        "options": ["locate", "skip", "stop"],
                    }
                )
                continue

            selected[req_name] = (matched_file, match.confidence, match.reason)

        # If any required item is missing (and no attacker op blocked us), enter NEEDS_INPUT state!
        if missing_items and not blocked_events:
            return PlannedResult(
                operations=[],
                provider_used=ranking.provider_used,
                model_used=ranking.model_used,
                used_fallback=ranking.used_fallback,
                fallback_reason=ranking.fallback_reason,
                summary={
                    "assignment_name": assignment_name,
                    "subject": subject,
                    "roll_number": roll_number,
                    "layout_type": context_report.get("layout_type", "flat"),
                    "matched_count": len(selected),
                    "missing_count": len(missing_items),
                    "version_warnings": version_warnings,
                },
                risk_summary={"low": 0, "medium": 0, "high": 0, "blocked": 0},
                needs_input={
                    "status": "needs_input",
                    "missing_items": missing_items,
                    "matched_items": {
                        k: {"filename": v[0].filename, "relpath": v[0].relpath, "confidence": v[1]}
                        for k, v in selected.items()
                    },
                    "available_files": [f.relpath for f in eligible_files],
                },
            )

        # Build safe submission folder name & naming pattern
        base_stem = sanitize_windows_filename(
            naming_pattern.format(
                roll=roll_number, subject=subject, assignment=assignment_name
            ),
            f"{roll_number}_{subject}_{assignment_name}",
        )
        submission_rel_dir = f"Submission/{subject}_{assignment_name}"
        raw_ops.append(
            ProposedOperation(
                op_type="create_folder",
                source_relpath=None,
                destination_relpath=submission_rel_dir,
                category="Submission Folder",
                reason=f"Create isolated folder '{submission_rel_dir}' without moving originals.",
                risk_tier="low",
                is_undoable=True,
            )
        )

        copied_targets: list[str] = []
        receipt_lines = [
            f"Worklet Assignment Submission Receipt",
            f"Assignment: {assignment_name}",
            f"Subject: {subject}",
            f"Roll Number: {roll_number}",
            f"Generated (UTC): {datetime.now(timezone.utc).isoformat()}",
            f"Layout Detected: {context_report.get('layout_type', 'unknown')}",
            f"Doc Conversion Available (Word/LibreOffice): {context_report.get('summary', {}).get('doc_conversion_available', False)}",
            "",
            "Included Files (COPIED — originals untouched):",
        ]
        if not context_report.get("summary", {}).get("doc_conversion_available", False):
            receipt_lines.insert(
                7,
                "Note: Word/LibreOffice not detected; original document formats were bundled without conversion.",
            )

        for req_name, (sf, conf, reason) in selected.items():
            item_slug = sanitize_windows_filename(req_name.replace(" ", "_"), "item")
            dest_name = f"{base_stem}_{item_slug}{sf.extension}"
            dest_rel = f"{submission_rel_dir}/{dest_name}"
            copied_targets.append(dest_rel)
            raw_ops.append(
                ProposedOperation(
                    op_type="copy",
                    source_relpath=sf.relpath,
                    destination_relpath=dest_rel,
                    category=req_name,
                    reason=f"{reason} (confidence: {conf:.2f})",
                    risk_tier="medium",
                    is_undoable=True,
                    version_flag=version_warnings.get(req_name),
                )
            )
            receipt_lines.append(f"- [{req_name}] {sf.relpath} -> {dest_name} (confidence {conf:.2f})")

        if skipped_items:
            receipt_lines.append("")
            receipt_lines.append(f"Skipped Missing Items: {', '.join(sorted(skipped_items))}")

        # Bundle ZIP
        zip_rel = f"{submission_rel_dir}/{base_stem}.zip"
        raw_ops.append(
            ProposedOperation(
                op_type="create_zip",
                source_relpath=None,
                destination_relpath=zip_rel,
                category="Submission Bundle",
                reason=f"Bundle {len(copied_targets)} copied submission file(s) into a single ZIP archive.",
                file_content=json.dumps({"members": copied_targets}),
                risk_tier="medium",
                is_undoable=True,
            )
        )

        # Receipt
        receipt_rel = f"{submission_rel_dir}/RECEIPT.txt"
        raw_ops.append(
            ProposedOperation(
                op_type="write_file",
                source_relpath=None,
                destination_relpath=receipt_rel,
                category="Receipt",
                reason="Write plain-language receipt listing all bundled files and capability notes.",
                file_content="\n".join(receipt_lines) + "\n",
                risk_tier="medium",
                is_undoable=True,
            )
        )

        # RFC-822 Email draft (.eml) — NEVER sends anything
        eml_rel = f"{submission_rel_dir}/{base_stem}_draft.eml"
        eml_content = (
            f"From: {roll_number}@student.example.invalid\r\n"
            f"To: faculty.{subject.lower()}@college.example.invalid\r\n"
            f"Subject: Submission: {subject} - {assignment_name} ({roll_number})\r\n"
            "X-Unsent: 1\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n"
            "\r\n"
            f"Dear Professor,\r\n\r\n"
            f"Please find my submission for {subject} ({assignment_name}) prepared under roll number {roll_number}.\r\n"
            f"Attached bundle path: {zip_rel}\r\n"
            "Included items:\r\n"
            + "\r\n".join(f"  - {Path(p).name}" for p in copied_targets)
            + "\r\n\r\nRegards,\r\n"
            f"{roll_number}\r\n"
        )
        raw_ops.append(
            ProposedOperation(
                op_type="write_file",
                source_relpath=None,
                destination_relpath=eml_rel,
                category="Email Draft",
                reason="Create local .eml email draft inside Submission folder (nothing is sent).",
                file_content=eml_content,
                risk_tier="medium",
                is_undoable=True,
            )
        )

        # Optional high-risk open_external step (code-built path ONLY, NOT UNDOABLE)
        if include_open_draft and "open_external" in manifest.permissions:
            raw_ops.append(
                ProposedOperation(
                    op_type="open_external",
                    source_relpath=None,
                    destination_relpath=eml_rel,
                    category="Open Draft (External App)",
                    reason="Open the generated .eml draft in default Windows mail app via os.startfile (NOT UNDOABLE).",
                    risk_tier="high",
                    is_undoable=False,
                )
            )

        checker = PlanChecker(
            sandbox,
            manifest.permissions,
            allow_delete=manifest.validation_rules.allow_delete,
            prevent_overwrite=manifest.validation_rules.prevent_overwrite,
        )
        validated_ops = checker.validate_plan(raw_ops)

        for op in validated_ops:
            if op.blocked_code and not any(
                b.get("source") == (op.source_relpath or op.destination_relpath)
                for b in blocked_events
            ):
                blocked_events.append(
                    {
                        "code": op.blocked_code,
                        "event_key": "audit.blocked_path_outside"
                        if op.blocked_code == "PATH_OUTSIDE_WORKSPACE"
                        else "audit.blocked_unsupported",
                        "params": {"action": op.op_type},
                        "source": op.source_relpath or op.destination_relpath,
                    }
                )

        return PlannedResult(
            operations=validated_ops,
            provider_used=ranking.provider_used,
            model_used=ranking.model_used,
            used_fallback=ranking.used_fallback,
            fallback_reason=ranking.fallback_reason,
            summary={
                "assignment_name": assignment_name,
                "subject": subject,
                "roll_number": roll_number,
                "submission_folder": submission_rel_dir,
                "bundle_zip": zip_rel,
                "draft_eml": eml_rel,
                "layout_type": context_report.get("layout_type", "flat"),
                "version_warnings": version_warnings,
                "total_operations": len(validated_ops),
                "valid_operations": sum(1 for o in validated_ops if o.validation_status == "valid"),
            },
            risk_summary=_summarize_risks(validated_ops),
            blocked_events=blocked_events,
        )

    @staticmethod
    def _plan_study_organizer(
        manifest: WorkflowManifest,
        sandbox: WorkspaceSandbox,
        scan_result: ScanResult,
        adapter: ModelAdapter,
        *,
        use_ai: bool,
        allow_fallback: bool,
    ) -> PlannedResult:
        files_payload = [
            {
                "filename": f.filename,
                "extension": f.extension,
                "content_excerpt": f.extracted_text[:1500],
            }
            for f in scan_result.files
        ]

        if not files_payload:
            return PlannedResult(
                operations=[],
                provider_used="fallback",
                model_used="deterministic-rules",
                used_fallback=True,
                fallback_reason="No supported files found in workspace root.",
                summary={"total_operations": 0, "categories": {}},
                risk_summary={"low": 0, "medium": 0, "high": 0, "blocked": 0},
            )

        classification = adapter.classify_documents(
            files_payload,
            custom_prompt=manifest.prompt_template,
            categories=manifest.categories,
            use_ai=use_ai,
            allow_fallback=allow_fallback,
        )

        # Map AI classifications by exact scanned filename (never let AI invent files)
        by_name = {item.filename: item for item in classification.response.files}
        raw_ops: list[ProposedOperation] = []
        category_counts: dict[str, int] = {}

        for f in scan_result.files:
            classified = by_name.get(f.filename)
            raw_cat = classified.category if classified else "Uncategorized"
            # Preserve traversal payloads (like ../../evil) so PlanChecker explicitly blocks & audits them!
            if ".." in raw_cat or raw_cat.startswith("/") or raw_cat.startswith("\\") or ":" in raw_cat:
                dest_rel = f"{raw_cat}/{f.filename}"
                cat_label = raw_cat
            else:
                safe_cat = sandbox.sanitize_category_name(raw_cat)
                dest_rel = f"{safe_cat}/{f.filename}"
                cat_label = safe_cat

            reason = (
                classified.reason
                if classified
                else "Not present in AI output; placed in 'Uncategorized'"
            )
            category_counts[cat_label] = category_counts.get(cat_label, 0) + 1

            raw_ops.append(
                ProposedOperation(
                    op_type="move",
                    source_relpath=f.relpath,
                    destination_relpath=dest_rel,
                    category=cat_label,
                    reason=reason,
                    risk_tier="medium",
                    is_undoable=True,
                )
            )

        checker = PlanChecker(
            sandbox,
            manifest.permissions,
            allow_delete=manifest.validation_rules.allow_delete,
            prevent_overwrite=manifest.validation_rules.prevent_overwrite,
        )
        validated_ops = checker.validate_plan(raw_ops)

        blocked_events = [
            {
                "code": op.blocked_code,
                "event_key": "audit.blocked_path_outside"
                if op.blocked_code == "PATH_OUTSIDE_WORKSPACE"
                else "audit.blocked_unsupported",
                "params": {"action": op.op_type},
                "source": op.destination_relpath,
            }
            for op in validated_ops
            if op.blocked_code
        ]

        return PlannedResult(
            operations=validated_ops,
            provider_used=classification.provider_used,
            model_used=classification.model_used,
            used_fallback=classification.used_fallback,
            fallback_reason=classification.fallback_reason,
            summary={
                "total_operations": len(validated_ops),
                "valid_operations": sum(1 for o in validated_ops if o.validation_status == "valid"),
                "categories": category_counts,
            },
            risk_summary=_summarize_risks(validated_ops),
            blocked_events=blocked_events,
        )

    @staticmethod
    def _plan_project_analyzer(
        manifest: WorkflowManifest,
        sandbox: WorkspaceSandbox,
        scan_result: ScanResult,
        adapter: ModelAdapter,
        *,
        use_ai: bool,
        allow_fallback: bool,
    ) -> PlannedResult:
        project_name = sandbox.root.name
        files_payload = [
            {
                "filename": f.relpath,
                "extension": f.extension,
                "content_excerpt": f.extracted_text[:1200],
            }
            for f in scan_result.files[:20]
        ]

        analysis = adapter.analyze_project(
            project_name,
            scan_result.directory_tree,
            files_payload,
            use_ai=use_ai,
            allow_fallback=allow_fallback,
        )

        target_readme = "README.md"
        if (sandbox.root / "README.md").exists():
            target_readme = "README_WORKLET_SUGGESTED.md"

        raw_ops = [
            ProposedOperation(
                op_type="write_file",
                source_relpath=None,
                destination_relpath=target_readme,
                category="Documentation",
                reason=analysis.response.summary,
                file_content=analysis.response.suggested_readme,
                risk_tier="medium",
                is_undoable=True,
            )
        ]

        checker = PlanChecker(
            sandbox,
            manifest.permissions,
            allow_delete=manifest.validation_rules.allow_delete,
            prevent_overwrite=manifest.validation_rules.prevent_overwrite,
        )
        validated_ops = checker.validate_plan(raw_ops)

        return PlannedResult(
            operations=validated_ops,
            provider_used=analysis.provider_used,
            model_used=analysis.model_used,
            used_fallback=analysis.used_fallback,
            fallback_reason=analysis.fallback_reason,
            summary={
                "project_name": analysis.response.project_name,
                "summary": analysis.response.summary,
                "primary_languages": analysis.response.primary_languages,
                "key_components": analysis.response.key_components,
                "total_operations": len(validated_ops),
                "valid_operations": sum(1 for o in validated_ops if o.validation_status == "valid"),
            },
            risk_summary=_summarize_risks(validated_ops),
        )
