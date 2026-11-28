"""Domain enumerations persisted as portable VARCHAR columns.

``native_enum=False`` keeps the schema portable across PostgreSQL and the
SQLite database used by the test-suite, while CHECK constraints still reject
unknown values at the database level.
"""

from __future__ import annotations

import enum


class StrEnum(enum.StrEnum):
    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class VMStatus(StrEnum):
    REQUESTED = "requested"
    QUEUED = "queued"
    PROVISIONING = "provisioning"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    RESTARTING = "restarting"
    FAILED = "failed"
    DELETING = "deleting"
    DELETED = "deleted"


class JobType(StrEnum):
    CREATE = "create"
    START = "start"
    STOP = "stop"
    RESTART = "restart"
    DELETE = "delete"
    SNAPSHOT = "snapshot"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class NodeStatus(StrEnum):
    ONLINE = "online"
    MAINTENANCE = "maintenance"
    OFFLINE = "offline"


class ReservationState(StrEnum):
    HELD = "held"
    COMMITTED = "committed"
    RELEASED = "released"
    EXPIRED = "expired"


class VolumeStatus(StrEnum):
    AVAILABLE = "available"
    ATTACHED = "attached"
    CREATING = "creating"
    DELETING = "deleting"
    ERROR = "error"
    DELETED = "deleted"


class SnapshotStatus(StrEnum):
    CREATING = "creating"
    AVAILABLE = "available"
    ERROR = "error"
    DELETED = "deleted"


class IPKind(StrEnum):
    PRIVATE = "private"
    PUBLIC = "public"


class AuditOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    DENIED = "denied"


class IssueKind(StrEnum):
    MISSING_VM = "missing_vm"
    UNEXPECTED_VM = "unexpected_vm"
    CONFIG_MISMATCH = "config_mismatch"
    STATE_MISMATCH = "state_mismatch"
    STALE_RESERVATION = "stale_reservation"
    ORPHANED_RESOURCE = "orphaned_resource"


class ReconcileStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    PUBLISHED = "published"
    FAILED = "failed"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
