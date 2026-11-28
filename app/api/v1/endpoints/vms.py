"""Virtual machine endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.core.logging import get_request_id
from app.core.pagination import Pagination, paginate, pagination_params
from app.models import VirtualMachine
from app.models.enums import VMStatus
from app.schemas.common import Page
from app.schemas.infrastructure import (
    LifecycleTransitionRead,
    VMActionResponse,
    VMCreate,
    VMCreateResponse,
    VMRead,
    VMUpdate,
)
from app.services import provisioning
from app.services import vms as vm_service

router = APIRouter()

SORTABLE = {
    "created_at": VirtualMachine.created_at,
    "-created_at": VirtualMachine.created_at,
    "name": VirtualMachine.name,
    "-name": VirtualMachine.name,
    "status": VirtualMachine.status,
    "-status": VirtualMachine.status,
}


@router.get("", response_model=Page[VMRead])
async def list_vms(
    ctx: Annotated[AuthContext, Depends(require_permission("vm:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[Pagination, Depends(pagination_params)],
    status_filter: VMStatus | None = Query(default=None, alias="status"),
    region: str | None = None,
    search: str | None = Query(default=None, max_length=80),
    node_id: int | None = None,
    sort: str = Query(default="-created_at"),
) -> Any:
    stmt = select(VirtualMachine).where(
        VirtualMachine.organization_id == ctx.organization_id,
        VirtualMachine.deleted_at.is_(None),
    )
    if status_filter:
        stmt = stmt.where(VirtualMachine.status == status_filter)
    if region:
        stmt = stmt.where(VirtualMachine.region == region)
    if node_id:
        stmt = stmt.where(VirtualMachine.node_id == node_id)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(
            or_(VirtualMachine.name.ilike(like), VirtualMachine.hostname.ilike(like))
        )
    field = sort.lstrip("-")
    column = SORTABLE.get(field, VirtualMachine.created_at)
    stmt = stmt.order_by(column.desc() if sort.startswith("-") else column.asc())
    return await paginate(db, stmt, pagination, schema=VMRead)


@router.post("", response_model=VMCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_vm(
    payload: VMCreate,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Any:
    vms, jobs, replay = await provisioning.create_vms(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        payload=payload,
        idempotency_key=idempotency_key,
        request_id=get_request_id(),
    )
    return {
        "virtual_machines": [VMRead.model_validate(vm) for vm in vms],
        "jobs": jobs,
        "idempotent_replay": replay,
    }


@router.get("/{vm_id}", response_model=VMRead)
async def get_vm(
    vm_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await vm_service.get_vm(
        db, organization_id=ctx.organization_id, vm_id=vm_id
    )


@router.patch("/{vm_id}", response_model=VMRead)
async def update_vm(
    vm_id: int,
    payload: VMUpdate,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    vm = await vm_service.get_vm(db, organization_id=ctx.organization_id, vm_id=vm_id)
    return await vm_service.update_vm(db, vm=vm, payload=payload, actor_user_id=ctx.user.id)


@router.delete("/{vm_id}", response_model=VMActionResponse)
async def delete_vm(
    vm_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:delete"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    vm = await vm_service.get_vm(db, organization_id=ctx.organization_id, vm_id=vm_id)
    job = await vm_service.request_delete(db, vm=vm, actor_user_id=ctx.user.id)
    return {
        "virtual_machine_id": vm.id,
        "status": vm.status,
        "job_id": job.id,
        "message": "Deletion queued",
    }


@router.post("/{vm_id}/actions/{action}", response_model=VMActionResponse)
async def vm_action(
    vm_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:power"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    action: str = Path(pattern="^(start|stop|restart|reboot)$"),
) -> Any:
    vm = await vm_service.get_vm(db, organization_id=ctx.organization_id, vm_id=vm_id)
    job = await vm_service.request_power_action(
        db, vm=vm, action="restart" if action == "reboot" else action, actor_user_id=ctx.user.id
    )
    return {
        "virtual_machine_id": vm.id,
        "status": vm.status,
        "job_id": job.id,
        "message": f"{action} queued",
    }


@router.get("/{vm_id}/activity", response_model=list[LifecycleTransitionRead])
async def vm_activity(
    vm_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("vm:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await vm_service.activity(
        db, organization_id=ctx.organization_id, vm_id=vm_id
    )
