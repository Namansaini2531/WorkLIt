"""Trust Center routes: Trust Card retrieval and live security test suite execution."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from worklet.database import get_db
from worklet.engine.trust_center import TrustCenterService
from worklet.models.db_models import Workflow
from worklet.models.schemas import TrustCardResponse

router = APIRouter(prefix="/api/trust", tags=["Trust Center"])


def _find_workflow(db: Session, workflow_id: str) -> Workflow:
    wf = (
        db.query(Workflow)
        .filter((Workflow.id == workflow_id) | (Workflow.slug == workflow_id))
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return wf


@router.get("/{workflow_id}", response_model=TrustCardResponse)
def get_trust_card(workflow_id: str, db: Session = Depends(get_db)):
    wf = _find_workflow(db, workflow_id)
    return TrustCenterService.get_trust_card(db, wf)


@router.post("/{workflow_id}/test", response_model=TrustCardResponse)
def run_trust_tests(workflow_id: str, db: Session = Depends(get_db)):
    wf = _find_workflow(db, workflow_id)
    return TrustCenterService.run_trust_suite(db, wf)
