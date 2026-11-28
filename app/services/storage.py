"""Storage services: volumes, attachments and snapshots."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound
from app.models import Snapshot, VirtualMachine, Volume
from app.models.enums import SnapshotStatus, VolumeStatus
from app.schemas.storage import VolumeCreate
from app.services import audit
from app.services import quota as quota_service
from app.services.quota import QuotaRequest


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def create_volume(
    session: AsyncSession,
    *,
    organization_id: int,
    payload: VolumeCreate,
    actor_user_id: int | None,
    provider_name: str,
) -> Volume:
    await quota_service.reserve(session, organization_id, QuotaRequest(disk_gb=payload.size_gb))
    volume = Volume(
        organization_id=organization_id,
        name=payload.name,
        size_gb=payload.size_gb,
        status=VolumeStatus.AVAILABLE,
        node_id=payload.node_id,
        provider=provider_name,
        provider_volume_id=f"vol-{uuid.uuid4().hex[:12]}",
    )
    session.add(volume)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Conflict("A volume with that name already exists") from exc
    audit.record(
        session,
        action="volume.created",
        resource_type="volume",
        resource_id=volume.id,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        details={"size_gb": payload.size_gb},
    )
    await session.commit()
    await session.refresh(volume)
    return volume


async def get_volume(session: AsyncSession, *, organization_id: int, volume_id: int) -> Volume:
    volume = (
        await session.execute(
            select(Volume).where(
                Volume.id == volume_id,
                Volume.organization_id == organization_id,
                Volume.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if volume is None:
        raise NotFound("Volume not found")
    return volume


async def attach_volume(
    session: AsyncSession,
    *,
    volume: Volume,
    virtual_machine_id: int,
    actor_user_id: int | None,
) -> Volume:
    vm = (
        await session.execute(
            select(VirtualMachine).where(
                VirtualMachine.id == virtual_machine_id,
                VirtualMachine.organization_id == volume.organization_id,
                VirtualMachine.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if vm is None:
        raise NotFound("Virtual machine not found")
    if volume.attached_vm_id is not None:
        raise Conflict("Volume is already attached")
    if volume.status != VolumeStatus.AVAILABLE:
        raise Conflict(f"Volume is not attachable in state {volume.status.value}")
    volume.attached_vm_id = vm.id
    volume.status = VolumeStatus.ATTACHED
    audit.record(
        session,
        action="volume.attached",
        resource_type="volume",
        resource_id=volume.id,
        organization_id=volume.organization_id,
        actor_user_id=actor_user_id,
        details={"virtual_machine_id": vm.id},
    )
    await session.commit()
    await session.refresh(volume)
    return volume


async def detach_volume(
    session: AsyncSession, *, volume: Volume, actor_user_id: int | None
) -> Volume:
    if volume.attached_vm_id is None:
        raise Conflict("Volume is not attached")
    previous = volume.attached_vm_id
    volume.attached_vm_id = None
    volume.status = VolumeStatus.AVAILABLE
    audit.record(
        session,
        action="volume.detached",
        resource_type="volume",
        resource_id=volume.id,
        organization_id=volume.organization_id,
        actor_user_id=actor_user_id,
        details={"virtual_machine_id": previous},
    )
    await session.commit()
    await session.refresh(volume)
    return volume


async def create_snapshot(
    session: AsyncSession, *, volume: Volume, name: str, actor_user_id: int | None
) -> Snapshot:
    snapshot = Snapshot(
        organization_id=volume.organization_id,
        volume_id=volume.id,
        name=name,
        size_gb=volume.size_gb,
        # Metadata is recorded synchronously; no external storage operation is
        # claimed. A provider-backed snapshot job is on the roadmap.
        status=SnapshotStatus.AVAILABLE,
        provider_snapshot_id=f"snap-{uuid.uuid4().hex[:12]}",
    )
    session.add(snapshot)
    audit.record(
        session,
        action="volume.snapshot_created",
        resource_type="snapshot",
        resource_id=name,
        organization_id=volume.organization_id,
        actor_user_id=actor_user_id,
        details={"volume_id": volume.id, "size_gb": volume.size_gb},
    )
    await session.commit()
    await session.refresh(snapshot)
    return snapshot


async def delete_volume(
    session: AsyncSession, *, volume: Volume, actor_user_id: int | None
) -> None:
    if volume.attached_vm_id is not None:
        raise Conflict("Detach the volume before deleting it")
    volume.deleted_at = _utcnow()
    volume.status = VolumeStatus.DELETED
    await quota_service.release(
        session, volume.organization_id, QuotaRequest(disk_gb=volume.size_gb)
    )
    audit.record(
        session,
        action="volume.deleted",
        resource_type="volume",
        resource_id=volume.id,
        organization_id=volume.organization_id,
        actor_user_id=actor_user_id,
    )
    await session.commit()
