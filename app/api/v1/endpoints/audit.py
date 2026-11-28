"""Audit event endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.core.pagination import Pagination, paginate, pagination_params
from app.models import AuditEvent
from app.models.enums import AuditOutcome
from app.schemas.audit import AuditEventRead
from app.schemas.common import Page

router = APIRouter()


@router.get("", response_model=Page[AuditEventRead])
async def list_audit_events(
    ctx: Annotated[AuthContext, Depends(require_permission("audit:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[Pagination, Depends(pagination_params)],
    action: str | None = Query(default=None, max_length=80),
    resource_type: str | None = Query(default=None, max_length=60),
    outcome: AuditOutcome | None = None,
    actor_user_id: int | None = None,
    search: str | None = Query(default=None, max_length=80),
    since: datetime | None = None,
    until: datetime | None = None,
) -> Any:
    stmt = select(AuditEvent).where(AuditEvent.organization_id == ctx.organization_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome)
    if actor_user_id:
        stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
    if since:
        stmt = stmt.where(AuditEvent.created_at >= since)
    if until:
        stmt = stmt.where(AuditEvent.created_at <= until)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(AuditEvent.action.ilike(like), AuditEvent.resource_type.ilike(like))
        )
    stmt = stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    return await paginate(db, stmt, pagination, schema=AuditEventRead)


@router.get("/actions", response_model=list[str])
async def distinct_actions(
    ctx: Annotated[AuthContext, Depends(require_permission("audit:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    rows = (
        await db.execute(
            select(AuditEvent.action)
            .where(AuditEvent.organization_id == ctx.organization_id)
            .distinct()
            .order_by(AuditEvent.action)
        )
    ).scalars()
    return list(rows)
