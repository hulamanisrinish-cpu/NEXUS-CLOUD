"""Scheduler preview/explanation endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.schemas.infrastructure import (
    PlacementCandidate,
    SchedulerComparison,
    SchedulerDecisionRead,
    SchedulerPreviewRequest,
)
from app.services import vms as vm_service

router = APIRouter()


@router.post("/preview", response_model=SchedulerComparison)
async def preview(
    payload: SchedulerPreviewRequest,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    decisions = await vm_service.scheduler_preview(db, payload)
    mapped = [
        SchedulerDecisionRead(
            strategy=decision.strategy,
            selected_node_id=decision.selected.id if decision.selected else None,
            selected_node_name=decision.selected.name if decision.selected else None,
            score=decision.score,
            evaluated_nodes=decision.evaluated,
            feasible_nodes=decision.feasible,
            latency_ms=decision.latency_ms,
            candidates=[
                PlacementCandidate(
                    node_id=candidate.node.id,
                    node_name=candidate.node.name,
                    score=candidate.score,
                    feasible=candidate.feasible,
                    reason=candidate.reason,
                )
                for candidate in decision.candidates
            ],
        )
        for decision in decisions
    ]
    recommendation = next(
        (decision.strategy for decision in decisions if decision.selected is not None), "none"
    )
    return {"request": payload, "decisions": mapped, "recommendation": recommendation}
