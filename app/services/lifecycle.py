"""VM lifecycle state machine.

State may only change through :func:`transition`, which rejects illegal edges
and records a transition row with actor, timestamp and error detail. No API
route writes ``VirtualMachine.status`` directly.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import InvalidStateTransition
from app.core.logging import get_logger
from app.models import LifecycleTransition, VirtualMachine
from app.models.enums import VMStatus

logger = get_logger("nexus.lifecycle")

ALLOWED_TRANSITIONS: dict[VMStatus, set[VMStatus]] = {
    VMStatus.REQUESTED: {VMStatus.QUEUED, VMStatus.FAILED, VMStatus.DELETING},
    VMStatus.QUEUED: {VMStatus.PROVISIONING, VMStatus.FAILED, VMStatus.DELETING},
    VMStatus.PROVISIONING: {VMStatus.RUNNING, VMStatus.FAILED, VMStatus.DELETING},
    VMStatus.RUNNING: {
        VMStatus.STOPPING,
        VMStatus.RESTARTING,
        VMStatus.FAILED,
        VMStatus.DELETING,
    },
    VMStatus.STOPPING: {VMStatus.STOPPED, VMStatus.FAILED, VMStatus.DELETING},
    VMStatus.STOPPED: {VMStatus.RESTARTING, VMStatus.QUEUED, VMStatus.FAILED, VMStatus.DELETING},
    VMStatus.RESTARTING: {VMStatus.RUNNING, VMStatus.FAILED, VMStatus.DELETING},
    VMStatus.FAILED: {
        VMStatus.QUEUED,
        VMStatus.PROVISIONING,
        VMStatus.DELETING,
        VMStatus.REQUESTED,
    },
    VMStatus.DELETING: {VMStatus.DELETED, VMStatus.FAILED},
    VMStatus.DELETED: set(),
}

TERMINAL_STATES = {VMStatus.DELETED}
POWER_OFF_STATES = {VMStatus.STOPPED, VMStatus.FAILED, VMStatus.DELETED}


class LifecycleError(InvalidStateTransition):
    pass


def can_transition(current: VMStatus, target: VMStatus) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, set())


def assert_transition(current: VMStatus, target: VMStatus) -> None:
    if current == target:
        return
    if not can_transition(current, target):
        raise LifecycleError(
            f"Cannot transition virtual machine from {current.value} to {target.value}",
            details={"from": current.value, "to": target.value},
        )


def transition(
    session: AsyncSession,
    vm: VirtualMachine,
    target: VMStatus,
    *,
    reason: str | None = None,
    actor_user_id: int | None = None,
    error_detail: str | None = None,
) -> LifecycleTransition | None:
    """Apply a validated transition and record history. Does not commit."""
    current = vm.status
    assert_transition(current, target)
    if current == target:
        return None
    vm.status = target
    vm.error_message = error_detail
    record = LifecycleTransition(
        virtual_machine_id=vm.id,
        from_status=current,
        to_status=target,
        reason=reason,
        actor_user_id=actor_user_id,
        error_detail=error_detail,
    )
    session.add(record)
    logger.info(
        "vm_state_transition",
        virtual_machine_id=vm.id,
        from_status=current.value,
        to_status=target.value,
        reason=reason,
    )
    return record
