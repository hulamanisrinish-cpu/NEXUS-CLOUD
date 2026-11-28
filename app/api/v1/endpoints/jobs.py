"""Provisioning job endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.core.errors import NotFound
from app.core.pagination import Pagination, paginate, pagination_params
from app.models import JobAttempt, ProvisioningJob
from app.models.enums import JobStatus, JobType
from app.schemas.common import Page
from app.schemas.infrastructure import JobDetail, JobRead
from app.services import provisioning

router = APIRouter()


@router.get("", response_model=Page[JobRead])
async def list_jobs(
    ctx: Annotated[AuthContext, Depends(require_permission("job:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[Pagination, Depends(pagination_params)],
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    job_type: JobType | None = Query(default=None, alias="type"),
    vm_id: int | None = None,
) -> Any:
    stmt = select(ProvisioningJob).where(ProvisioningJob.organization_id == ctx.organization_id)
    if status_filter:
        stmt = stmt.where(ProvisioningJob.status == status_filter)
    if job_type:
        stmt = stmt.where(ProvisioningJob.job_type == job_type)
    if vm_id:
        stmt = stmt.where(ProvisioningJob.virtual_machine_id == vm_id)
    stmt = stmt.order_by(ProvisioningJob.created_at.desc(), ProvisioningJob.id.desc())
    return await paginate(db, stmt, pagination, schema=JobRead)


@router.get("/summary")
async def job_summary(
    ctx: Annotated[AuthContext, Depends(require_permission("job:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(ProvisioningJob.status, ProvisioningJob.job_type, func.count())
            .where(ProvisioningJob.organization_id == ctx.organization_id)
            .group_by(ProvisioningJob.status, ProvisioningJob.job_type)
        )
    ).all()
    by_status: dict[str, int] = {status.value: 0 for status in JobStatus}
    by_type: dict[str, int] = {job_type.value: 0 for job_type in JobType}
    for status_value, type_value, count in rows:
        by_status[status_value.value] += int(count)
        by_type[type_value.value] += int(count)
    return {"by_status": by_status, "by_type": by_type, "total": sum(by_status.values())}


@router.get("/{job_id}", response_model=JobDetail)
async def get_job(
    job_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("job:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    job = (
        await db.execute(
            select(ProvisioningJob).where(
                ProvisioningJob.id == job_id,
                ProvisioningJob.organization_id == ctx.organization_id,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise NotFound("Provisioning job not found")
    attempts = list(
        (
            await db.execute(
                select(JobAttempt)
                .where(JobAttempt.job_id == job.id)
                .order_by(JobAttempt.attempt_no)
            )
        ).scalars()
    )
    data = JobRead.model_validate(job).model_dump()
    data["attempts_history"] = [
        {
            "attempt_no": attempt.attempt_no,
            "status": attempt.status.value,
            "worker_id": attempt.worker_id,
            "error": attempt.error,
            "duration_ms": attempt.duration_ms,
            "started_at": attempt.started_at,
            "finished_at": attempt.finished_at,
        }
        for attempt in attempts
    ]
    return data


@router.post("/{job_id}/cancel", response_model=JobRead)
async def cancel_job(
    job_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("job:cancel"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    job = (
        await db.execute(
            select(ProvisioningJob).where(
                ProvisioningJob.id == job_id,
                ProvisioningJob.organization_id == ctx.organization_id,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise NotFound("Provisioning job not found")
    await provisioning.cancel_job(db, job)
    return job
