"""Infrastructure state reconciliation.

Compares the control plane's desired state (database) with observed state from
the infrastructure provider. Discrepancies are recorded, never silently
repaired. Safe automatic actions are limited to:

* releasing reservations whose hold expired and whose job is gone;
* optionally aligning a VM's recorded power state with the provider when
  ``RECONCILE_AUTOHEAL_STATE`` is enabled.

Unexpected provider instances are reported only; they are never deleted
automatically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.errors import Conflict
from app.core.logging import get_logger
from app.core.metrics import RECONCILE_ISSUES, RECONCILE_RUNS
from app.models import (
    ProvisioningJob,
    ReconciliationIssue,
    ReconciliationRun,
    ResourceReservation,
    VirtualMachine,
    Volume,
)
from app.models.enums import (
    IssueKind,
    JobStatus,
    ReconcileStatus,
    ReservationState,
    Severity,
    VMStatus,
    VolumeStatus,
)
from app.providers import InstanceInfo, build_provider
from app.services import audit, lifecycle, scheduler
from app.services import quota as quota_service
from app.services.quota import QuotaRequest

logger = get_logger("nexus.reconciliation")

OBSERVABLE_STATES = {
    VMStatus.RUNNING,
    VMStatus.STOPPED,
    VMStatus.PROVISIONING,
    VMStatus.RESTARTING,
    VMStatus.STOPPING,
    VMStatus.FAILED,
}


@dataclass(slots=True)
class Discrepancy:
    kind: IssueKind
    severity: Severity
    organization_id: int | None
    virtual_machine_id: int | None = None
    provider_ref: str | None = None
    details: dict = field(default_factory=dict)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def run_reconciliation(
    session: AsyncSession,
    *,
    organization_id: int | None = None,
    actor_user_id: int | None = None,
    dry_run: bool = False,
) -> ReconciliationRun:
    run = ReconciliationRun(
        organization_id=organization_id, status=ReconcileStatus.RUNNING, actor_user_id=actor_user_id
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)

    provider_name = settings.PROVIDER
    session_factory = async_sessionmaker(session.bind, class_=AsyncSession, expire_on_commit=False)  # type: ignore[arg-type]
    provider = build_provider(provider_name, session_factory=session_factory)
    discrepancies: list[Discrepancy] = []
    checked = 0
    autohealed = 0

    try:
        observed: list[InstanceInfo] = await provider.list_instances()
        observed_by_id = {info.instance_id: info for info in observed}

        stmt = select(VirtualMachine).where(VirtualMachine.deleted_at.is_(None))
        if organization_id is not None:
            stmt = stmt.where(VirtualMachine.organization_id == organization_id)
        vms = list((await session.execute(stmt)).scalars().all())
        checked += len(vms)
        known_instance_ids = {vm.provider_instance_id for vm in vms if vm.provider_instance_id}

        for vm in vms:
            if not vm.provider_instance_id or vm.status not in OBSERVABLE_STATES:
                continue
            info = observed_by_id.get(vm.provider_instance_id)
            if info is None:
                discrepancies.append(
                    Discrepancy(
                        kind=IssueKind.MISSING_VM,
                        severity=Severity.CRITICAL,
                        organization_id=vm.organization_id,
                        virtual_machine_id=vm.id,
                        provider_ref=vm.provider_instance_id,
                        details={
                            "expected_status": vm.status.value,
                            "message": "Control plane records an instance the provider does not have",
                        },
                    )
                )
                continue

            if info.vcpu != vm.vcpu or info.memory_mb != vm.memory_mb:
                discrepancies.append(
                    Discrepancy(
                        kind=IssueKind.CONFIG_MISMATCH,
                        severity=Severity.WARNING,
                        organization_id=vm.organization_id,
                        virtual_machine_id=vm.id,
                        provider_ref=info.instance_id,
                        details={
                            "expected": {"vcpu": vm.vcpu, "memory_mb": vm.memory_mb},
                            "observed": {"vcpu": info.vcpu, "memory_mb": info.memory_mb},
                        },
                    )
                )

            desired = lifecycle_allowed_state(vm.status)
            if desired and info.state != desired:
                healed = False
                if settings.RECONCILE_AUTOHEAL_STATE and not dry_run:
                    target = VMStatus.RUNNING if info.state == "running" else VMStatus.STOPPED
                    if lifecycle.can_transition(vm.status, target) or vm.status == target:
                        lifecycle.transition(
                            session,
                            vm,
                            target,
                            reason="reconciliation autoheal",
                            error_detail=None,
                        )
                        healed = True
                        autohealed += 1
                discrepancies.append(
                    Discrepancy(
                        kind=IssueKind.STATE_MISMATCH,
                        severity=Severity.WARNING,
                        organization_id=vm.organization_id,
                        virtual_machine_id=vm.id,
                        provider_ref=info.instance_id,
                        details={
                            "expected": vm.status.value,
                            "observed": info.state,
                            "autohealed": healed,
                        },
                    )
                )

        if organization_id is None:
            for info in observed:
                if info.instance_id not in known_instance_ids:
                    discrepancies.append(
                        Discrepancy(
                            kind=IssueKind.UNEXPECTED_VM,
                            severity=Severity.WARNING,
                            organization_id=None,
                            provider_ref=info.instance_id,
                            details={
                                "name": info.name,
                                "state": info.state,
                                "message": "Provider instance has no control-plane record; "
                                "not deleted automatically",
                            },
                        )
                    )

        stale = await _stale_reservations(session, organization_id)
        checked += len(stale)
        for reservation, held_vm in stale:
            if not dry_run:
                reservation.state = ReservationState.EXPIRED
                reservation.released_at = _utcnow()
                if reservation.node_id:
                    await scheduler.release_capacity(
                        session,
                        reservation.node_id,
                        scheduler.PlacementRequest(
                            vcpu=reservation.vcpu,
                            memory_mb=reservation.memory_mb,
                            disk_gb=reservation.disk_gb,
                            region=held_vm.region if held_vm else "eu-central",
                        ),
                    )
                if held_vm is not None:
                    await quota_service.release(
                        session,
                        reservation.organization_id,
                        QuotaRequest(
                            vms=1,
                            vcpu=reservation.vcpu,
                            memory_mb=reservation.memory_mb,
                            disk_gb=reservation.disk_gb,
                        ),
                    )
                autohealed += 1
            discrepancies.append(
                Discrepancy(
                    kind=IssueKind.STALE_RESERVATION,
                    severity=Severity.INFO,
                    organization_id=reservation.organization_id,
                    virtual_machine_id=reservation.virtual_machine_id,
                    details={
                        "reservation_id": reservation.id,
                        "expired_at": _as_utc(reservation.expires_at).isoformat(),
                        "released": not dry_run,
                    },
                )
            )

        orphan_stmt = select(Volume).where(
            Volume.deleted_at.is_(None),
            Volume.attached_vm_id.is_not(None),
            Volume.status == VolumeStatus.ATTACHED,
        )
        if organization_id is not None:
            orphan_stmt = orphan_stmt.where(Volume.organization_id == organization_id)
        orphan_volumes = list((await session.execute(orphan_stmt)).scalars().all())
        checked += len(orphan_volumes)
        for volume in orphan_volumes:
            attached_vm: VirtualMachine | None = (
                await session.execute(
                    select(VirtualMachine).where(VirtualMachine.id == volume.attached_vm_id)
                )
            ).scalar_one_or_none()
            if attached_vm is None or attached_vm.deleted_at is not None:
                discrepancies.append(
                    Discrepancy(
                        kind=IssueKind.ORPHANED_RESOURCE,
                        severity=Severity.WARNING,
                        organization_id=volume.organization_id,
                        virtual_machine_id=volume.attached_vm_id,
                        details={
                            "volume_id": volume.id,
                            "volume_name": volume.name,
                            "message": "Volume is attached to a missing or deleted VM",
                        },
                    )
                )

        for item in discrepancies:
            session.add(
                ReconciliationIssue(
                    run_id=run.id,
                    organization_id=item.organization_id,
                    virtual_machine_id=item.virtual_machine_id,
                    kind=item.kind,
                    severity=item.severity,
                    provider_ref=item.provider_ref,
                    details=item.details,
                )
            )

        run.status = ReconcileStatus.COMPLETED
        run.resources_checked = checked
        run.discrepancy_count = len(discrepancies)
        run.autohealed_count = autohealed
        run.finished_at = _utcnow()
        RECONCILE_RUNS.labels(outcome="completed").inc()
        audit.record(
            session,
            action="reconciliation.completed",
            resource_type="reconciliation_run",
            resource_id=run.id,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            details={
                "checked": checked,
                "discrepancies": len(discrepancies),
                "autohealed": autohealed,
                "dry_run": dry_run,
            },
        )
        await session.commit()
    except Exception as exc:
        await session.rollback()
        run = (
            await session.execute(select(ReconciliationRun).where(ReconciliationRun.id == run.id))
        ).scalar_one()
        run.status = ReconcileStatus.FAILED
        run.error = f"{type(exc).__name__}: {exc}"[:500]
        run.finished_at = _utcnow()
        RECONCILE_RUNS.labels(outcome="failed").inc()
        await session.commit()
        logger.exception("reconciliation_failed", run_id=run.id)
        raise
    finally:
        await provider.close()

    await _refresh_issue_gauge(session)
    return run


def lifecycle_allowed_state(status: VMStatus) -> str | None:
    if status == VMStatus.RUNNING:
        return "running"
    if status == VMStatus.STOPPED:
        return "stopped"
    return None


async def _stale_reservations(
    session: AsyncSession, organization_id: int | None
) -> list[tuple[ResourceReservation, VirtualMachine | None]]:
    stmt = select(ResourceReservation).where(
        ResourceReservation.state == ReservationState.HELD,
        ResourceReservation.expires_at < _utcnow(),
    )
    if organization_id is not None:
        stmt = stmt.where(ResourceReservation.organization_id == organization_id)
    results = []
    for reservation in (await session.execute(stmt)).scalars().all():
        active_job = (
            await session.execute(
                select(func.count())
                .select_from(ProvisioningJob)
                .where(
                    ProvisioningJob.virtual_machine_id == reservation.virtual_machine_id,
                    ProvisioningJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
                )
            )
        ).scalar_one()
        if active_job:
            continue
        vm = None
        if reservation.virtual_machine_id:
            vm = (
                await session.execute(
                    select(VirtualMachine).where(
                        VirtualMachine.id == reservation.virtual_machine_id
                    )
                )
            ).scalar_one_or_none()
        results.append((reservation, vm))
    return results


async def _refresh_issue_gauge(session: AsyncSession) -> None:
    rows = (
        await session.execute(
            select(ReconciliationIssue.kind, func.count())
            .where(ReconciliationIssue.resolved.is_(False))
            .group_by(ReconciliationIssue.kind)
        )
    ).all()
    counts = {kind.value: count for kind, count in rows}
    for kind in IssueKind:
        RECONCILE_ISSUES.labels(kind=kind.value).set(int(counts.get(kind.value, 0)))


async def resolve_issue(session: AsyncSession, issue_id: int) -> ReconciliationIssue:
    issue = (
        await session.execute(
            select(ReconciliationIssue).where(ReconciliationIssue.id == issue_id)
        )
    ).scalar_one_or_none()
    if issue is None:
        raise Conflict("Reconciliation issue not found")
    issue.resolved = True
    await session.commit()
    await _refresh_issue_gauge(session)
    return issue
