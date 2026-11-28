"""Networking endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.core.errors import NotFound
from app.models import IPAllocation, Network, SecurityGroup, Subnet
from app.schemas.common import Message
from app.schemas.networking import (
    IPAllocationCreate,
    IPAllocationRead,
    NetworkCreate,
    NetworkRead,
    SecurityGroupCreate,
    SecurityGroupRead,
    SubnetCreate,
    SubnetRead,
)
from app.services import networking as network_service

router = APIRouter()


@router.get("", response_model=list[NetworkRead])
async def list_networks(
    ctx: Annotated[AuthContext, Depends(require_permission("network:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return list(
        (
            await db.execute(
                select(Network)
                .where(
                    Network.organization_id == ctx.organization_id,
                    Network.deleted_at.is_(None),
                )
                .order_by(Network.id)
            )
        ).scalars()
    )


@router.post("", response_model=NetworkRead, status_code=status.HTTP_201_CREATED)
async def create_network(
    payload: NetworkCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("network:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await network_service.create_network(
        db,
        organization_id=ctx.organization_id,
        payload=payload,
        actor_user_id=ctx.user.id,
    )


@router.get("/{network_id}", response_model=NetworkRead)
async def get_network(
    network_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("network:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    network = (
        await db.execute(
            select(Network).where(
                Network.id == network_id, Network.organization_id == ctx.organization_id
            )
        )
    ).scalar_one_or_none()
    if network is None:
        raise NotFound("Network not found")
    return network


@router.get("/{network_id}/subnets", response_model=list[SubnetRead])
async def list_subnets(
    network_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("network:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return list(
        (
            await db.execute(
                select(Subnet)
                .where(
                    Subnet.network_id == network_id,
                    Subnet.organization_id == ctx.organization_id,
                )
                .order_by(Subnet.id)
            )
        ).scalars()
    )


@router.post(
    "/{network_id}/subnets", response_model=SubnetRead, status_code=status.HTTP_201_CREATED
)
async def create_subnet(
    network_id: int,
    payload: SubnetCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("network:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    network = (
        await db.execute(
            select(Network).where(
                Network.id == network_id, Network.organization_id == ctx.organization_id
            )
        )
    ).scalar_one_or_none()
    if network is None:
        raise NotFound("Network not found")
    return await network_service.create_subnet(
        db, organization_id=ctx.organization_id, network=network, payload=payload
    )


@router.get("/ip-allocations/all", response_model=list[IPAllocationRead])
async def list_allocations(
    ctx: Annotated[AuthContext, Depends(require_permission("network:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return list(
        (
            await db.execute(
                select(IPAllocation)
                .where(IPAllocation.organization_id == ctx.organization_id)
                .order_by(IPAllocation.id)
            )
        ).scalars()
    )


@router.post(
    "/ip-allocations", response_model=IPAllocationRead, status_code=status.HTTP_201_CREATED
)
async def allocate_ip(
    payload: IPAllocationCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("network:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await network_service.allocate_ip(
        db,
        organization_id=ctx.organization_id,
        payload=payload,
        actor_user_id=ctx.user.id,
    )


@router.delete("/ip-allocations/{allocation_id}", response_model=Message)
async def release_ip(
    allocation_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("network:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    await network_service.release_ip(
        db,
        organization_id=ctx.organization_id,
        allocation_id=allocation_id,
        actor_user_id=ctx.user.id,
    )
    return {"message": "IP allocation released"}


@router.get("/security-groups/all", response_model=list[SecurityGroupRead])
async def list_security_groups(
    ctx: Annotated[AuthContext, Depends(require_permission("network:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return list(
        (
            await db.execute(
                select(SecurityGroup)
                .where(SecurityGroup.organization_id == ctx.organization_id)
                .order_by(SecurityGroup.id)
            )
        ).scalars()
    )


@router.post(
    "/security-groups", response_model=SecurityGroupRead, status_code=status.HTTP_201_CREATED
)
async def create_security_group(
    payload: SecurityGroupCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("network:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    group = SecurityGroup(
        organization_id=ctx.organization_id,
        name=payload.name,
        description=payload.description,
        rules=[rule.model_dump() for rule in payload.rules],
    )
    db.add(group)
    await db.commit()
    await db.refresh(group)
    return group
