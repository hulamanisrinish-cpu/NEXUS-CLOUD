"""Audit trail helpers.

Audit rows are added to the caller's transaction so an audit record and the
state change it describes commit or roll back together.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import org_id_var, user_id_var
from app.models import AuditEvent
from app.models.enums import AuditOutcome


def record(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | int | None = None,
    organization_id: int | None = None,
    actor_user_id: int | None = None,
    outcome: AuditOutcome = AuditOutcome.SUCCESS,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        outcome=outcome,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:255] or None,
        request_id=request_id,
        details=details or {},
    )
    session.add(event)
    if organization_id:
        org_id_var.set(str(organization_id))
    if actor_user_id:
        user_id_var.set(str(actor_user_id))
    return event
