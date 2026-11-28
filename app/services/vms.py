"""Virtual machine query and mutation services."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, ValidationFailure
from app.models import (
    ComputeNode,
    LifecycleTransition,
    ProvisioningJob,
    ResourceReservation,
    VirtualMachine,
)
from app.models.enums import JobType, ReservationState, VMStatus
from app.schemas.infrastructure import SchedulerPreviewRequest, VMUpdate
from app.services import audit, lifecycle, provisioning, scheduler
from app.services import quota as quota_service
from app.services.quota import QuotaRequest


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def get_vm(
    session: AsyncSession, *, organization_id: int, vm_id: int, include_deleted: bool = False
) -> VirtualMachine:
    stmt = select(VirtualMachine).where(
        VirtualMachine.id == vm_id, VirtualMachine.organization_id == organization_id
    )
    if not include_deleted:
        stmt = stmt.where(VirtualMachine.deleted_at.is_(None))
    vm = (await session.execute(stmt)).scalar_one_or_none()
    if vm is None:
        # Cross-tenant and missing resources are indistinguishable by design.
        raise NotFound("Virtual machine not found")
    return vm


async def activity(
    session: AsyncSession, *, organization_id: int, vm_id: int
) -> list[LifecycleTransition]:
    await get_vm(session, organization_id=organization_id, vm_id=vm_id, include_deleted=True)
    return list(
        (
            await session.execute(
                select(LifecycleTransition)
                .where(LifecycleTransition.virtual_machine_id == vm_id)
                .order_by(LifecycleTransition.created_at, LifecycleTransition.id)
            )
        )
        .scalars()
        .all()
    )


async def update_vm(
    session: AsyncSession,
    *,
    vm: VirtualMachine,
    payload: VMUpdate,
    actor_user_id: int | None,
) -> VirtualMachine:
    if payload.tags is not None or payload.metadata is not None:
        if payload.tags is not None:
            vm.tags = sorted(set(payload.tags))
        if payload.metadata is not None:
            vm.metadata_json = payload.metadata

    resize_fields = {
        "vcpu": payload.vcpu,
        "memory_mb": payload.memory_mb,
        "disk_gb": payload.disk_gb,
    }
    if any(value is not None for value in resize_fields.values()):
        if vm.status not in (VMStatus.STOPPED, VMStatus.FAILED):
            raise Conflict(
                "A virtual machine can only be resized while stopped or failed",
                details={"status": vm.status.value},
            )
        new_vcpu = payload.vcpu or vm.vcpu
        new_memory = payload.memory_mb or vm.memory_mb
        new_disk = payload.disk_gb or vm.disk_gb
        delta = QuotaRequest(
            vcpu=new_vcpu - vm.vcpu,
            memory_mb=new_memory - vm.memory_mb,
            disk_gb=new_disk - vm.disk_gb,
        )
        positive = QuotaRequest(
            vcpu=max(0, delta.vcpu),
            memory_mb=max(0, delta.memory_mb),
            disk_gb=max(0, delta.disk_gb),
        )
        negative = QuotaRequest(
            vcpu=max(0, -delta.vcpu),
            memory_mb=max(0, -delta.memory_mb),
            disk_gb=max(0, -delta.disk_gb),
        )
        if positive.vcpu or positive.memory_mb or positive.disk_gb:
            await quota_service.reserve(session, vm.organization_id, positive)
        if negative.vcpu or negative.memory_mb or negative.disk_gb:
            await quota_service.release(session, vm.organization_id, negative)

        if vm.node_id:
            node = (
                await session.execute(select(ComputeNode).where(ComputeNode.id == vm.node_id))
            ).scalar_one_or_none()
            if node is None:
                raise ValidationFailure("Virtual machine has no compute node for resizing")
            if positive.vcpu or positive.memory_mb or positive.disk_gb:
                reserved = await scheduler.reserve_capacity(
                    session,
                    node,
                    scheduler.PlacementRequest(
                        vcpu=positive.vcpu,
                        memory_mb=positive.memory_mb,
                        disk_gb=positive.disk_gb,
                        region=vm.region,
                    ),
                )
                if not reserved:
                    raise Conflict("Compute node cannot accommodate the resize")
            if negative.vcpu or negative.memory_mb or negative.disk_gb:
                await scheduler.release_capacity(
                    session,
                    node.id,
                    scheduler.PlacementRequest(
                        vcpu=negative.vcpu,
                        memory_mb=negative.memory_mb,
                        disk_gb=negative.disk_gb,
                        region=vm.region,
                    ),
                )
            reservation = (
                await session.execute(
                    select(ResourceReservation)
                    .where(
                        ResourceReservation.virtual_machine_id == vm.id,
                        ResourceReservation.state.in_(
                            [ReservationState.HELD, ReservationState.COMMITTED]
                        ),
                    )
                    .order_by(ResourceReservation.id.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if reservation:
                reservation.vcpu = new_vcpu
                reservation.memory_mb = new_memory
                reservation.disk_gb = new_disk
        vm.vcpu, vm.memory_mb, vm.disk_gb = new_vcpu, new_memory, new_disk

    audit.record(
        session,
        action="vm.updated",
        resource_type="virtual_machine",
        resource_id=vm.id,
        organization_id=vm.organization_id,
        actor_user_id=actor_user_id,
        details=payload.model_dump(exclude_unset=True, mode="json"),
    )
    await session.commit()
    await session.refresh(vm)
    return vm


async def request_power_action(
    session: AsyncSession,
    *,
    vm: VirtualMachine,
    action: str,
    actor_user_id: int | None,
) -> ProvisioningJob:
    allowed = {
        "start": (JobType.START, {VMStatus.STOPPED}, VMStatus.STOPPED),
        "stop": (JobType.STOP, {VMStatus.RUNNING}, VMStatus.RUNNING),
        "restart": (JobType.RESTART, {VMStatus.RUNNING}, VMStatus.RUNNING),
    }
    if action not in allowed:
        raise ValidationFailure(f"Unsupported power action '{action}'")
    job_type, allowed_states, _ = allowed[action]
    if vm.status not in allowed_states:
        raise Conflict(
            f"Cannot {action} a virtual machine in state {vm.status.value}",
            details={"status": vm.status.value, "allowed": sorted(s.value for s in allowed_states)},
        )
    if not vm.provider_instance_id:
        raise Conflict("Virtual machine has not been provisioned by a provider yet")

    job = provisioning.enqueue_job(
        session,
        organization_id=vm.organization_id,
        vm_id=vm.id,
        job_type=job_type,
        payload={"vm_id": vm.id, "action": action},
        requested_by_id=actor_user_id,
    )
    await quota_service.reserve(session, vm.organization_id, QuotaRequest(jobs=1))
    provisioning.add_outbox(
        session, "provisioning.job.queued", {"vm_id": vm.id, "action": action}
    )
    audit.record(
        session,
        action=f"vm.{action}_requested",
        resource_type="virtual_machine",
        resource_id=vm.id,
        organization_id=vm.organization_id,
        actor_user_id=actor_user_id,
        details={"status": vm.status.value},
    )
    await session.commit()
    return job


async def request_delete(
    session: AsyncSession, *, vm: VirtualMachine, actor_user_id: int | None
) -> ProvisioningJob:
    if vm.status in (VMStatus.DELETED, VMStatus.DELETING):
        raise Conflict("Virtual machine is already being deleted")
    lifecycle.transition(
        session, vm, VMStatus.DELETING, reason="delete requested", actor_user_id=actor_user_id
    )
    job = provisioning.enqueue_job(
        session,
        organization_id=vm.organization_id,
        vm_id=vm.id,
        job_type=JobType.DELETE,
        payload={"vm_id": vm.id},
        requested_by_id=actor_user_id,
    )
    await quota_service.reserve(session, vm.organization_id, QuotaRequest(jobs=1))
    provisioning.add_outbox(session, "provisioning.job.queued", {"vm_id": vm.id, "type": "delete"})
    audit.record(
        session,
        action="vm.delete_requested",
        resource_type="virtual_machine",
        resource_id=vm.id,
        organization_id=vm.organization_id,
        actor_user_id=actor_user_id,
    )
    await session.commit()
    return job


async def latest_reservation(
    session: AsyncSession, vm_id: int
) -> ResourceReservation | None:
    return (
        await session.execute(
            select(ResourceReservation)
            .where(ResourceReservation.virtual_machine_id == vm_id)
            .order_by(ResourceReservation.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def scheduler_preview(
    session: AsyncSession, request: SchedulerPreviewRequest
) -> list[scheduler.PlacementDecision]:
    placement = scheduler.PlacementRequest(
        vcpu=request.vcpu,
        memory_mb=request.memory_mb,
        disk_gb=request.disk_gb,
        region=request.region,
        availability_zone=request.availability_zone,
        strategy=request.strategy,
        anti_affinity_tags=request.anti_affinity_tags,
    )
    if request.strategy:
        return [await scheduler.evaluate(session, placement)]
    return await scheduler.compare_strategies(session, placement)
