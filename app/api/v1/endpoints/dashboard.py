"""Aggregated dashboard data (real database aggregates, no fabricated metrics)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.models import (
    AuditEvent,
    ComputeNode,
    ProvisioningJob,
    ReconciliationIssue,
    ResourceReservation,
    VirtualMachine,
)
from app.models.enums import JobStatus, ReservationState, VMStatus
from app.services import quota as quota_service

router = APIRouter()


@router.get("/summary")
async def summary(
    ctx: Annotated[AuthContext, Depends(require_permission("org:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    org_id = ctx.organization_id

    vm_rows = (
        await db.execute(
            select(VirtualMachine.status, func.count())
            .where(
                VirtualMachine.organization_id == org_id,
                VirtualMachine.deleted_at.is_(None),
            )
            .group_by(VirtualMachine.status)
        )
    ).all()
    vm_counts = {status.value: 0 for status in VMStatus}
    for status_value, count in vm_rows:
        vm_counts[status_value.value] = int(count)

    job_rows = (
        await db.execute(
            select(ProvisioningJob.status, func.count())
            .where(ProvisioningJob.organization_id == org_id)
            .group_by(ProvisioningJob.status)
        )
    ).all()
    job_counts = {status.value: 0 for status in JobStatus}
    for job_status_value, count in job_rows:
        job_counts[job_status_value.value] = int(count)

    nodes = list((await db.execute(select(ComputeNode).order_by(ComputeNode.id))).scalars())
    capacity = {
        "nodes": len(nodes),
        "online": sum(1 for node in nodes if node.status.value == "online"),
        "total_vcpu": sum(node.total_vcpu for node in nodes),
        "reserved_vcpu": sum(node.reserved_vcpu for node in nodes),
        "total_memory_mb": sum(node.total_memory_mb for node in nodes),
        "reserved_memory_mb": sum(node.reserved_memory_mb for node in nodes),
        "total_storage_gb": sum(node.total_storage_gb for node in nodes),
        "reserved_storage_gb": sum(node.reserved_storage_gb for node in nodes),
    }

    reservations = (
        await db.execute(
            select(ResourceReservation.state, func.count())
            .where(ResourceReservation.organization_id == org_id)
            .group_by(ResourceReservation.state)
        )
    ).all()
    reservation_counts = {state.value: 0 for state in ReservationState}
    for state_value, count in reservations:
        reservation_counts[state_value.value] = int(count)

    recent_audit = list(
        (
            await db.execute(
                select(AuditEvent)
                .where(AuditEvent.organization_id == org_id)
                .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
                .limit(10)
            )
        ).scalars()
    )
    open_issues = int(
        (
            await db.execute(
                select(func.count())
                .select_from(ReconciliationIssue)
                .where(
                    ReconciliationIssue.organization_id == org_id,
                    ReconciliationIssue.resolved.is_(False),
                )
            )
        ).scalar_one()
    )

    return {
        "organization_id": org_id,
        "vms": vm_counts,
        "jobs": job_counts,
        "capacity": capacity,
        "reservations": reservation_counts,
        "quota": await quota_service.usage_snapshot(db, org_id),
        "reconciliation_open_issues": open_issues,
        "recent_audit": [
            {
                "id": event.id,
                "action": event.action,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id,
                "outcome": event.outcome.value,
                "created_at": event.created_at,
            }
            for event in recent_audit
        ],
    }
