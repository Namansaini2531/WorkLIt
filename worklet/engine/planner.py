"""Workflow Planners: convert scan results + AI suggestions into safe ProposedOperations."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from worklet.engine.ai_adapter import ModelAdapter
from worklet.engine.plan_checker import PlanChecker, ProposedOperation
from worklet.engine.sandbox import WorkspaceSandbox
from worklet.engine.scanner import ScanResult
from worklet.models.schemas import WorkflowManifest


@dataclass
class PlannedResult:
    operations: list[ProposedOperation]
    provider_used: str
    model_used: str
    used_fallback: bool
    fallback_reason: str | None = None
    summary: dict = field(default_factory=dict)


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
    ) -> PlannedResult:
        if manifest.template_type == "project_analyzer":
            return WorkflowPlanner._plan_project_analyzer(
                manifest, sandbox, scan_result, adapter, use_ai=use_ai, allow_fallback=allow_fallback
            )
        return WorkflowPlanner._plan_study_organizer(
            manifest, sandbox, scan_result, adapter, use_ai=use_ai, allow_fallback=allow_fallback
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
            safe_cat = sandbox.sanitize_category_name(raw_cat)
            reason = (
                classified.reason
                if classified
                else "Not present in AI output; placed in 'Uncategorized'"
            )
            dest_rel = f"{safe_cat}/{f.filename}"
            category_counts[safe_cat] = category_counts.get(safe_cat, 0) + 1

            raw_ops.append(
                ProposedOperation(
                    op_type="move",
                    source_relpath=f.relpath,
                    destination_relpath=dest_rel,
                    category=safe_cat,
                    reason=reason,
                )
            )

        checker = PlanChecker(
            sandbox,
            manifest.permissions,
            allow_delete=manifest.validation_rules.allow_delete,
            prevent_overwrite=manifest.validation_rules.prevent_overwrite,
        )
        validated_ops = checker.validate_plan(raw_ops)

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
        )
