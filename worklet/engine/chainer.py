"""Workflow Chainer: executes ordered workflows with explicit output-to-input mapping, stage approvals, and reverse undo."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from worklet.engine.audit import emit_audit_event
from worklet.engine.step_runner import StepRunner
from worklet.models.db_models import (
    ChainRun,
    ExecutionRun,
    RegisteredWorkspace,
    Workflow,
    WorkflowChain,
)


class ChainRunner:
    """Runs multi-stage workflow chains with per-stage preview/approval and reverse-order undo."""

    @staticmethod
    def start_chain(
        db: Session,
        chain: WorkflowChain,
        workspace: RegisteredWorkspace,
        *,
        use_ai: bool = True,
        lang: str = "en",
        inputs: dict[str, Any] | None = None,
    ) -> tuple[ChainRun, ExecutionRun]:
        stages = chain.stages_json or []
        if not stages:
            raise ValueError(f"Chain '{chain.slug}' has no stages.")

        chain_run = ChainRun(
            chain_id=chain.id,
            workspace_id=workspace.id,
            status="awaiting_stage_approval",
            current_stage=0,
            stage_run_ids_json=[],
            outputs_json={"initial_workspace_id": workspace.id},
            inputs_json=inputs or {},
        )
        db.add(chain_run)
        db.flush()

        emit_audit_event(
            db,
            chain_run_id=chain_run.id,
            step="chain",
            action="start_chain",
            status="info",
            risk_tier="low",
            event_key="audit.chain_started",
            params={"chain": chain.name, "stages": len(stages)},
        )

        # Preview stage 1
        first_stage = stages[0]
        wf = db.query(Workflow).filter(Workflow.slug == first_stage["workflow_slug"]).first()
        if wf is None:
            raise ValueError(f"Chain stage workflow not found: {first_stage['workflow_slug']}")

        run = StepRunner.generate_preview(
            db,
            wf,
            workspace,
            use_ai=use_ai,
            lang=lang,
            inputs=inputs or {},
            chain_run_id=chain_run.id,
        )
        chain_run.stage_run_ids_json = [run.id]
        db.commit()
        db.refresh(chain_run)
        db.refresh(run)
        return chain_run, run

    @staticmethod
    def advance_chain_stage(
        db: Session,
        chain_run: ChainRun,
        *,
        approve_current: bool = True,
        confirm_high_risk: bool = False,
        confirmation_text: str = "",
        use_ai: bool = True,
        lang: str = "en",
    ) -> dict[str, Any]:
        """Approve current stage (executing it), pass its output to the next stage's preview, or finish."""
        chain = db.get(WorkflowChain, chain_run.chain_id)
        if chain is None:
            raise ValueError("Chain definition missing.")
        stages = chain.stages_json or []
        stage_ids = list(chain_run.stage_run_ids_json or [])
        if not stage_ids:
            raise ValueError("Chain run has no active stage.")

        cur_run = db.get(ExecutionRun, stage_ids[-1])
        if cur_run is None:
            raise ValueError("Current stage ExecutionRun not found.")

        if not approve_current:
            StepRunner.reject_run(db, cur_run)
            chain_run.status = "failed"
            db.commit()
            return {"chain_run": chain_run, "current_run": cur_run, "done": True}

        if cur_run.status == "preview_ready":
            cur_run = StepRunner.approve_and_execute(
                db,
                cur_run,
                confirm_high_risk=confirm_high_risk,
                confirmation_text=confirmation_text,
            )

        cur_stage_def = stages[chain_run.current_stage]
        outputs = dict(chain_run.outputs_json or {})
        out_key = cur_stage_def.get("output_key")
        if out_key:
            outputs[out_key] = cur_run.workspace_id
        chain_run.outputs_json = outputs

        emit_audit_event(
            db,
            run_id=cur_run.id,
            chain_run_id=chain_run.id,
            step="chain",
            action="stage_completed",
            status="ok",
            risk_tier="low",
            event_key="audit.chain_stage_done",
            params={
                "stage": chain_run.current_stage + 1,
                "workflow": cur_run.workflow.name if cur_run.workflow else cur_run.workflow_id,
            },
        )

        next_idx = chain_run.current_stage + 1
        if next_idx >= len(stages):
            chain_run.status = "completed"
            chain_run.completed_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(chain_run)
            return {"chain_run": chain_run, "current_run": cur_run, "done": True}

        # Map output -> next stage input
        next_stage = stages[next_idx]
        mapping = next_stage.get("input_mapping") or {}
        next_ws_id = outputs.get(mapping.get("workspace_id", ""), chain_run.workspace_id)
        next_ws = db.get(RegisteredWorkspace, next_ws_id)
        if next_ws is None:
            raise ValueError(f"Mapped workspace '{next_ws_id}' not found.")

        next_wf = db.query(Workflow).filter(Workflow.slug == next_stage["workflow_slug"]).first()
        if next_wf is None:
            raise ValueError(f"Next stage workflow '{next_stage['workflow_slug']}' not found.")

        next_run = StepRunner.generate_preview(
            db,
            next_wf,
            next_ws,
            use_ai=use_ai,
            lang=lang,
            inputs=chain_run.inputs_json or {},
            chain_run_id=chain_run.id,
        )
        chain_run.current_stage = next_idx
        chain_run.stage_run_ids_json = stage_ids + [next_run.id]
        chain_run.status = "awaiting_stage_approval"
        db.commit()
        db.refresh(chain_run)
        db.refresh(next_run)
        return {"chain_run": chain_run, "current_run": next_run, "done": False}

    @staticmethod
    def undo_chain(db: Session, chain_run: ChainRun) -> dict[str, Any]:
        """Undo every completed stage in exact REVERSE order."""
        chain = db.get(WorkflowChain, chain_run.chain_id)
        stage_ids = list(reversed(chain_run.stage_run_ids_json or []))
        results = []
        all_ok = True
        for rid in stage_ids:
            run = db.get(ExecutionRun, rid)
            if run is None or run.status not in ("completed", "failed"):
                continue
            res = StepRunner.undo_run(db, run)
            results.append(
                {
                    "run_id": rid,
                    "workflow": run.workflow.slug if run.workflow else "",
                    "success": res.success,
                    "restored_count": res.restored_count,
                    "skipped_modified_count": res.skipped_modified_count,
                    "errors": res.errors,
                }
            )
            if not res.success:
                all_ok = False

        if all_ok:
            chain_run.status = "undone"
            chain_run.undone_at = datetime.now(timezone.utc)
        emit_audit_event(
            db,
            chain_run_id=chain_run.id,
            step="chain",
            action="undo_chain",
            status="ok" if all_ok else "error",
            risk_tier="low",
            event_key="audit.chain_undone",
            params={"chain": chain.name if chain else chain_run.chain_id, "stages": len(results)},
        )
        db.commit()
        return {"success": all_ok, "stages_undone": results}
