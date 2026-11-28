"""Audit and reconciliation schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.enums import AuditOutcome, IssueKind, ReconcileStatus, Severity
from app.schemas.common import ORMModel


class AuditEventRead(ORMModel):
    id: int
    organization_id: int | None
    actor_user_id: int | None
    action: str
    resource_type: str
    resource_id: str | None
    outcome: AuditOutcome
    ip_address: str | None
    request_id: str | None
    details: dict[str, Any]
    created_at: datetime


class IssueRead(ORMModel):
    id: int
    kind: IssueKind
    severity: Severity
    organization_id: int | None
    virtual_machine_id: int | None
    provider_ref: str | None
    details: dict[str, Any]
    resolved: bool
    created_at: datetime


class RunRead(ORMModel):
    id: int
    organization_id: int | None
    status: ReconcileStatus
    resources_checked: int
    discrepancy_count: int
    autohealed_count: int
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class RunDetail(RunRead):
    issues: list[IssueRead] = []


class ReconcileRequest(BaseModel):
    organization_id: int | None = None
    dry_run: bool = False
