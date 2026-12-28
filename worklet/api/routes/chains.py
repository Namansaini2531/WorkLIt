"""Workflow Chain API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.chainer import ChainRunner
from worklet.models.db_models import ChainRun, RegisteredWorkspace, WorkflowChain
from worklet.models.schemas import ChainCreateRequest, ChainRunRequest, ExecutionRunOut

router = APIRouter(prefix="/api/chains", tags=["Chains"])


def _serialize_chain_run(cr: ChainRun) -> dict:
    return {
        "id": cr.id,
        "chain_id": cr.chain_id,
        "workspace_id": cr.workspace_id,
        "status": cr.status,
        "current_stage": cr.current_stage,
        "stage_run_ids": cr.stage_run_ids_json,
        "outputs": cr.outputs_json,
        "created_at": cr.created_at,
        "completed_at": cr.completed_at,
        "undone_at": cr.undone_at,
    }


@router.get("")
def list_chains(db: Session = Depends(get_db)):
    chains = db.query(WorkflowChain).order_by(WorkflowChain.created_at.asc()).all()
    return [
        {
            "id": c.id,
            "slug": c.slug,
            "name": c.name,
            "description": c.description,
            "stages": c.stages_json,
            "created_at": c.created_at,
        }
        for c in chains
    ]


@router.get("/runs")
def list_chain_runs(db: Session = Depends(get_db)):
    runs = db.query(ChainRun).order_by(ChainRun.created_at.desc()).limit(25).all()
    return [_serialize_chain_run(r) for r in runs]


@router.post("")
def create_chain(payload: ChainCreateRequest, db: Session = Depends(get_db)):
    if db.query(WorkflowChain).filter(WorkflowChain.slug == payload.slug).first():
        raise HTTPException(status_code=409, detail=f"Chain '{payload.slug}' already exists.")
    chain = WorkflowChain(
        slug=payload.slug,
        name=payload.name,
        description=payload.description,
        stages_json=payload.stages,
    )
    db.add(chain)
    db.commit()
    db.refresh(chain)
    return {
        "id": chain.id,
        "slug": chain.slug,
        "name": chain.name,
        "description": chain.description,
        "stages": chain.stages_json,
    }


@router.post("/{chain_id}/run")
def start_chain_run(chain_id: str, payload: ChainRunRequest, db: Session = Depends(get_db)):
    chain = (
        db.query(WorkflowChain)
        .filter((WorkflowChain.id == chain_id) | (WorkflowChain.slug == chain_id))
        .first()
    )
    if chain is None:
        raise HTTPException(status_code=404, detail="Chain not found")
    ws = db.get(RegisteredWorkspace, payload.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Registered workspace not found")
    try:
        cr, run = ChainRunner.start_chain(
            db, chain, ws, use_ai=payload.use_ai, lang=payload.lang, inputs=payload.inputs
        )
        return {
            "chain_run": _serialize_chain_run(cr),
            "current_run": ExecutionRunOut.model_validate(run).model_dump(),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/runs/{chain_run_id}/advance")
def advance_chain(
    chain_run_id: str,
    approve: bool = True,
    confirm_high_risk: bool = False,
    confirmation_text: str = "",
    use_ai: bool = True,
    lang: str = "en",
    db: Session = Depends(get_db),
):
    cr = db.get(ChainRun, chain_run_id)
    if cr is None:
        raise HTTPException(status_code=404, detail="Chain run not found")
    try:
        res = ChainRunner.advance_chain_stage(
            db,
            cr,
            approve_current=approve,
            confirm_high_risk=confirm_high_risk,
            confirmation_text=confirmation_text,
            use_ai=use_ai,
            lang=lang,
        )
        return {
            "chain_run": _serialize_chain_run(res["chain_run"]),
            "current_run": ExecutionRunOut.model_validate(res["current_run"]).model_dump(),
            "done": res["done"],
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/runs/{chain_run_id}/undo")
def undo_chain_run(chain_run_id: str, db: Session = Depends(get_db)):
    cr = db.get(ChainRun, chain_run_id)
    if cr is None:
        raise HTTPException(status_code=404, detail="Chain run not found")
    return ChainRunner.undo_chain(db, cr)
