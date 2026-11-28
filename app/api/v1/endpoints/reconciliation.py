"""Reconciliation endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.database import get_db
from app.core.errors import NotFound
from app.core.pagination import Pagination, paginate, pagination_params
from app.models import ReconciliationIssue, ReconciliationRun
from app.schemas.audit import IssueRead, ReconcileRequest, RunDetail, RunRead
from app.schemas.common import Page
from app.services import reconciliation as recon_service

router = APIRouter()


def _run_detail(run, issues) -> dict:  # noqa: ANN001
    data = RunRead.model_validate(run).model_dump()
    data["issues"] = [IssueRead.model_validate(issue) for issue in issues]
    return data


@router.post("/run", response_model=RunDetail)
async def run_reconciliation(
    payload: ReconcileRequest,
    ctx: Annotated[AuthContext, Depends(require_permission("reconcile:run"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    run = await recon_service.run_reconciliation(
        db,
        organization_id=payload.organization_id or ctx.organization_id,
        actor_user_id=ctx.user.id,
        dry_run=payload.dry_run,
    )
    issues = list(
        (
            await db.execute(
                select(ReconciliationIssue).where(ReconciliationIssue.run_id == run.id)
            )
        ).scalars()
    )
    return _run_detail(run, issues)


@router.get("/runs", response_model=Page[RunRead])
async def list_runs(
    ctx: Annotated[AuthContext, Depends(require_permission("reconcile:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[Pagination, Depends(pagination_params)],
) -> Any:
    stmt = (
        select(ReconciliationRun)
        .where(ReconciliationRun.organization_id == ctx.organization_id)
        .order_by(ReconciliationRun.started_at.desc())
    )
    return await paginate(db, stmt, pagination, schema=RunRead)


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run(
    run_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("reconcile:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    run = (
        await db.execute(
            select(ReconciliationRun).where(
                ReconciliationRun.id == run_id,
                ReconciliationRun.organization_id == ctx.organization_id,
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise NotFound("Reconciliation run not found")
    issues = list(
        (
            await db.execute(
                select(ReconciliationIssue).where(ReconciliationIssue.run_id == run.id)
            )
        ).scalars()
    )
    return _run_detail(run, issues)


@router.get("/issues", response_model=Page[IssueRead])
async def list_issues(
    ctx: Annotated[AuthContext, Depends(require_permission("reconcile:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[Pagination, Depends(pagination_params)],
    resolved: bool | None = Query(default=False),
) -> Any:
    stmt = select(ReconciliationIssue).where(
        ReconciliationIssue.organization_id == ctx.organization_id
    )
    if resolved is not None:
        stmt = stmt.where(ReconciliationIssue.resolved.is_(resolved))
    stmt = stmt.order_by(ReconciliationIssue.created_at.desc())
    return await paginate(db, stmt, pagination, schema=IssueRead)


@router.post("/issues/{issue_id}/resolve", response_model=IssueRead)
async def resolve_issue(
    issue_id: int,
    ctx: Annotated[AuthContext, Depends(require_permission("reconcile:run"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    issue = (
        await db.execute(
            select(ReconciliationIssue).where(
                ReconciliationIssue.id == issue_id,
                ReconciliationIssue.organization_id == ctx.organization_id,
            )
        )
    ).scalar_one_or_none()
    if issue is None:
        raise NotFound("Reconciliation issue not found")
    return await recon_service.resolve_issue(db, issue_id)
