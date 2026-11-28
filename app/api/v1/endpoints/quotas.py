"""Organization quota endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.schemas.infrastructure import QuotaRead, QuotaUpdate, QuotaUtilization
from app.services import audit
from app.services import quota as quota_service

router = APIRouter()


@router.get("", response_model=QuotaRead)
async def get_quota(
    ctx: Annotated[AuthContext, Depends(require_permission("quota:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await quota_service.get_quota(db, ctx.organization_id)


@router.put("", response_model=QuotaRead)
async def update_quota(
    payload: QuotaUpdate,
    ctx: Annotated[AuthContext, Depends(require_permission("quota:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    quota = await quota_service.update_limits(
        db, ctx.organization_id, payload.model_dump(exclude_unset=True)
    )
    audit.record(
        db,
        action="quota.updated",
        resource_type="quota",
        resource_id=quota.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        details=payload.model_dump(exclude_unset=True),
    )
    await db.commit()
    await db.refresh(quota)
    return quota


@router.get("/usage", response_model=list[QuotaUtilization])
async def quota_usage(
    ctx: Annotated[AuthContext, Depends(require_permission("quota:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await quota_service.usage_snapshot(db, ctx.organization_id)
