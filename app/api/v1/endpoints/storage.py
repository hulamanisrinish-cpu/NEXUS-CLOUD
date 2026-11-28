"""Storage endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.config import settings
from app.core.database import get_db
from app.models import Snapshot, Volume
from app.schemas.common import Message
from app.schemas.storage import (
    SnapshotCreate,
    SnapshotRead,
    VolumeAttach,
    VolumeCreate,
    VolumeRead,
)
from app.services import storage as storage_service

router = APIRouter()


@router.get("", response_model=list[VolumeRead])
async def list_volumes(
    ctx: Annotated[AuthContext, Depends(require_permission("volume:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return list(
        (
            await db.execute(
                select(Volume)
                .where(
                    Volume.organization_id == ctx.organization_id,
                    Volume.deleted_at.is_(None),
                )
                .order_by(Volume.id)
            )
        ).scalars()
    )


@router.post("", response_model=VolumeRead, status_code=status.HTTP_201_CREATED)
async def create_volume(
    payload: VolumeCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await storage_service.create_volume(
        db,
        organization_id=ctx.organization_id,
        payload=payload,
        actor_user_id=ctx.user.id,
        provider_name=settings.PROVIDER,
    )


@router.get("/{volume_id}", response_model=VolumeRead)
async def get_volume(
    volume_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await storage_service.get_volume(
        db, organization_id=ctx.organization_id, volume_id=volume_id
    )


@router.post("/{volume_id}/attach", response_model=VolumeRead)
async def attach_volume(
    volume_id: int,
    payload: VolumeAttach,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    volume = await storage_service.get_volume(
        db, organization_id=ctx.organization_id, volume_id=volume_id
    )
    return await storage_service.attach_volume(
        db,
        volume=volume,
        virtual_machine_id=payload.virtual_machine_id,
        actor_user_id=ctx.user.id,
    )


@router.post("/{volume_id}/detach", response_model=VolumeRead)
async def detach_volume(
    volume_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    volume = await storage_service.get_volume(
        db, organization_id=ctx.organization_id, volume_id=volume_id
    )
    return await storage_service.detach_volume(db, volume=volume, actor_user_id=ctx.user.id)


@router.delete("/{volume_id}", response_model=Message)
async def delete_volume(
    volume_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    volume = await storage_service.get_volume(
        db, organization_id=ctx.organization_id, volume_id=volume_id
    )
    await storage_service.delete_volume(db, volume=volume, actor_user_id=ctx.user.id)
    return {"message": "Volume deleted"}


@router.get("/{volume_id}/snapshots", response_model=list[SnapshotRead])
async def list_snapshots(
    volume_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return list(
        (
            await db.execute(
                select(Snapshot)
                .where(
                    Snapshot.volume_id == volume_id,
                    Snapshot.organization_id == ctx.organization_id,
                    Snapshot.deleted_at.is_(None),
                )
                .order_by(Snapshot.id)
            )
        ).scalars()
    )


@router.post(
    "/{volume_id}/snapshots",
    response_model=SnapshotRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_snapshot(
    volume_id: int,
    payload: SnapshotCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("volume:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    volume = await storage_service.get_volume(
        db, organization_id=ctx.organization_id, volume_id=volume_id
    )
    return await storage_service.create_snapshot(
        db, volume=volume, name=payload.name, actor_user_id=ctx.user.id
    )
