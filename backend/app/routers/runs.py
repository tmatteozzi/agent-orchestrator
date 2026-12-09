"""Run records (evaluation data): read them and flag human intervention."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Orchestrator, Run, RunNode, User
from app.schemas import RunNodeOut, RunOut, RunPatchIn

router = APIRouter(prefix="/runs", tags=["runs"])


def _owned(user: User):
    return (
        select(Run)
        .join(Orchestrator, Orchestrator.id == Run.orchestrator_id)
        .where(Orchestrator.user_id == user.id)
    )


def _out(db: Session, runs: list[Run]) -> list[RunOut]:
    nodes: dict[uuid.UUID, list[RunNodeOut]] = {}
    if runs:
        for n in db.scalars(
            select(RunNode)
            .where(RunNode.run_id.in_([r.id for r in runs]))
            .order_by(RunNode.run_id, RunNode.position)
        ):
            nodes.setdefault(n.run_id, []).append(RunNodeOut.model_validate(n))
    return [
        RunOut.model_validate(r).model_copy(update={"nodes": nodes.get(r.id, [])}) for r in runs
    ]


def _run(db: Session, user: User, run_id: uuid.UUID) -> Run:
    run = db.scalar(_owned(user).where(Run.id == run_id))
    if run is None:
        raise HTTPException(404, "Ejecución no encontrada")
    return run


@router.get("", response_model=list[RunOut])
def list_runs(
    bank_task_id: str | None = None,
    chat_id: uuid.UUID | None = None,
    bank_only: bool = False,
    limit: int = Query(default=500, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _owned(user)
    if bank_task_id is not None:
        q = q.where(Run.bank_task_id == bank_task_id)
    if bank_only:
        q = q.where(Run.bank_task_id.is_not(None))
    if chat_id is not None:
        q = q.where(Run.chat_id == chat_id)
    runs = list(db.scalars(q.order_by(Run.started_at, Run.id).limit(limit).offset(offset)))
    return _out(db, runs)


@router.get("/{run_id}", response_model=RunOut)
def get_run(
    run_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _out(db, [_run(db, user, run_id)])[0]


@router.patch("/{run_id}", response_model=RunOut)
def patch_run(
    run_id: uuid.UUID,
    body: RunPatchIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Observer correction: mark (or unmark) a run as having needed human intervention."""
    run = _run(db, user, run_id)
    run.intervention = body.intervention
    db.commit()
    db.refresh(run)
    return _out(db, [run])[0]
