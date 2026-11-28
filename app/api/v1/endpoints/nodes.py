"""Compute node inventory (platform-owned)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission, require_superuser
from app.core.database import get_db
from app.core.errors import NotFound
from app.models import ComputeNode
from app.schemas.infrastructure import ComputeNodeCreate, ComputeNodeRead, ComputeNodeUpdate
from app.services import audit

router = APIRouter()


@router.get("", response_model=list[ComputeNodeRead])
async def list_nodes(
    ctx: Annotated[AuthContext, Depends(require_permission("node:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    nodes = list((await db.execute(select(ComputeNode).order_by(ComputeNode.id))).scalars())
    return nodes


@router.post("", response_model=ComputeNodeRead, status_code=status.HTTP_201_CREATED)
async def create_node(
    payload: ComputeNodeCreate,
    ctx: Annotated[AuthContext, Depends(require_superuser())],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    node = ComputeNode(
        name=payload.name,
        region=payload.region,
        availability_zone=payload.availability_zone,
        provider=payload.provider,
        provider_node_ref=payload.provider_node_ref or payload.name,
        total_vcpu=payload.total_vcpu,
        total_memory_mb=payload.total_memory_mb,
        total_storage_gb=payload.total_storage_gb,
        is_schedulable=payload.is_schedulable,
        last_heartbeat_at=datetime.now(UTC),
    )
    db.add(node)
    audit.record(
        db,
        action="compute_node.registered",
        resource_type="compute_node",
        resource_id=payload.name,
        actor_user_id=ctx.user.id,
        details=payload.model_dump(mode="json"),
    )
    await db.commit()
    await db.refresh(node)
    return node


@router.patch("/{node_id}", response_model=ComputeNodeRead)
async def update_node(
    node_id: int,
    payload: ComputeNodeUpdate,
    ctx: Annotated[AuthContext, Depends(require_superuser())],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    node = (
        await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    ).scalar_one_or_none()
    if node is None:
        raise NotFound("Compute node not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(node, key, value)
    audit.record(
        db,
        action="compute_node.updated",
        resource_type="compute_node",
        resource_id=node.name,
        actor_user_id=ctx.user.id,
        details=payload.model_dump(exclude_unset=True, mode="json"),
    )
    await db.commit()
    await db.refresh(node)
    return node


@router.get("/{node_id}", response_model=ComputeNodeRead)
async def get_node(
    node_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("node:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    node = (
        await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    ).scalar_one_or_none()
    if node is None:
        raise NotFound("Compute node not found")
    return node
