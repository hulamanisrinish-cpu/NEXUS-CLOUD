"""Quota accounting with atomic conditional updates.

Every reservation is a single ``UPDATE ... WHERE used + requested <= limit``
statement. The database decides the winner, so two concurrent requests cannot
both observe "1 slot left" and both succeed. No read-modify-write is performed
in Python.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import rowcount
from app.core.errors import QuotaExceeded
from app.core.metrics import QUOTA_RESERVATIONS
from app.models import Quota


@dataclass(slots=True)
class QuotaRequest:
    vcpu: int = 0
    memory_mb: int = 0
    disk_gb: int = 0
    vms: int = 0
    public_ips: int = 0
    jobs: int = 0


RESOURCE_LABELS = {
    "vms": ("max_vms", "used_vms", "virtual machines"),
    "vcpu": ("max_vcpu", "used_vcpu", "vCPU cores"),
    "memory_mb": ("max_memory_mb", "used_memory_mb", "memory (MB)"),
    "disk_gb": ("max_storage_gb", "used_storage_gb", "storage (GB)"),
    "public_ips": ("max_public_ips", "used_public_ips", "public IPs"),
    "jobs": ("max_active_jobs", "used_active_jobs", "active jobs"),
}


async def get_quota(session: AsyncSession, organization_id: int) -> Quota:
    quota = (
        await session.execute(select(Quota).where(Quota.organization_id == organization_id))
    ).scalar_one_or_none()
    if quota is None:
        quota = Quota(organization_id=organization_id)
        session.add(quota)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            quota = (
                await session.execute(select(Quota).where(Quota.organization_id == organization_id))
            ).scalar_one()
    return quota


async def reserve(session: AsyncSession, organization_id: int, request: QuotaRequest) -> Quota:
    """Atomically reserve quota. Raises :class:`QuotaExceeded` on refusal.

    The conditional ``UPDATE`` is issued before any read so that concurrent
    reservations contend on the database write lock instead of upgrading a
    read snapshot (which SQLite would reject and PostgreSQL would serialise).
    """
    conditions = [Quota.organization_id == organization_id]
    values = {}
    requested = {
        "vms": request.vms,
        "vcpu": request.vcpu,
        "memory_mb": request.memory_mb,
        "disk_gb": request.disk_gb,
        "public_ips": request.public_ips,
        "jobs": request.jobs,
    }
    for resource, amount in requested.items():
        if amount <= 0:
            continue
        limit_col, used_col, _label = RESOURCE_LABELS[resource]
        limit_attr = getattr(Quota, limit_col)
        used_attr = getattr(Quota, used_col)
        conditions.append(used_attr + amount <= limit_attr)
        values[used_col] = used_attr + amount

    if not values:
        return await get_quota(session, organization_id)

    result = await session.execute(update(Quota).where(*conditions).values(**values))
    if rowcount(result) == 1:
        QUOTA_RESERVATIONS.labels(outcome="accepted").inc()
        return await get_quota(session, organization_id)

    quota = (
        await session.execute(select(Quota).where(Quota.organization_id == organization_id))
    ).scalar_one_or_none()
    if quota is None:
        session.add(Quota(organization_id=organization_id))
        await session.flush()
        result = await session.execute(update(Quota).where(*conditions).values(**values))
        if rowcount(result) == 1:
            QUOTA_RESERVATIONS.labels(outcome="accepted").inc()
            return await get_quota(session, organization_id)

    QUOTA_RESERVATIONS.labels(outcome="rejected").inc()
    quota = quota or Quota(organization_id=organization_id)
    exceeded = _exceeded_resources(quota, request)
    raise QuotaExceeded(
        "Organization quota exceeded",
        details={
            "limits": {
                resource: {
                    "limit": getattr(quota, RESOURCE_LABELS[resource][0]),
                    "used": getattr(quota, RESOURCE_LABELS[resource][1]),
                    "requested": requested[resource],
                }
                for resource in exceeded
            }
        },
    )


def _exceeded_resources(quota: Quota, request: QuotaRequest) -> list[str]:
    exceeded = []
    for resource, limit_col, used_col in (
        ("vms", "max_vms", "used_vms"),
        ("vcpu", "max_vcpu", "used_vcpu"),
        ("memory_mb", "max_memory_mb", "used_memory_mb"),
        ("disk_gb", "max_storage_gb", "used_storage_gb"),
        ("public_ips", "max_public_ips", "used_public_ips"),
        ("jobs", "max_active_jobs", "used_active_jobs"),
    ):
        amount = getattr(request, resource if resource != "jobs" else "jobs")
        if amount and getattr(quota, used_col) + amount > getattr(quota, limit_col):
            exceeded.append(resource)
    return exceeded


async def release(session: AsyncSession, organization_id: int, request: QuotaRequest) -> None:
    """Return reserved quota, clamping at zero to stay consistent on retries."""
    values = {}
    for resource, amount in (
        ("vms", request.vms),
        ("vcpu", request.vcpu),
        ("memory_mb", request.memory_mb),
        ("disk_gb", request.disk_gb),
        ("public_ips", request.public_ips),
        ("jobs", request.jobs),
    ):
        if amount <= 0:
            continue
        used_col = RESOURCE_LABELS[resource][1]
        column = getattr(Quota, used_col)
        values[used_col] = case_max_zero(column - amount)
    if not values:
        return
    await session.execute(
        update(Quota).where(Quota.organization_id == organization_id).values(**values)
    )


def case_max_zero(expression):  # noqa: ANN001, ANN202
    from sqlalchemy import case

    return case((expression < 0, 0), else_=expression)


async def update_limits(session: AsyncSession, organization_id: int, values: dict) -> Quota:
    quota = await get_quota(session, organization_id)
    for key, value in values.items():
        if value is not None and hasattr(quota, key):
            setattr(quota, key, value)
    await session.flush()
    return quota


async def usage_snapshot(session: AsyncSession, organization_id: int) -> list[dict]:
    quota = await get_quota(session, organization_id)
    snapshot = []
    for resource in ("vms", "vcpu", "memory_mb", "disk_gb", "public_ips", "jobs"):
        limit_col, used_col, label = RESOURCE_LABELS[resource]
        limit = getattr(quota, limit_col)
        used = getattr(quota, used_col)
        snapshot.append(
            {
                "resource": label,
                "used": used,
                "limit": limit,
                "utilization": round(used / limit, 4) if limit else 0.0,
            }
        )
    return snapshot
