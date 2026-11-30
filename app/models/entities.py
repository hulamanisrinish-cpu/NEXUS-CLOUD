"""SQLAlchemy 2.0 ORM models for NEXUS CLOUD.

Design notes
------------
* Every tenant-owned table carries ``organization_id`` and every query in the
  API filters on it. Object-level authorization is enforced in the service
  layer, not only in the route.
* Capacity and quota counters are denormalised on purpose: they are only
  mutated through atomic conditional ``UPDATE`` statements, which is what makes
  concurrent allocation safe without long-held advisory locks.
* Lifecycle state is stored on ``virtual_machines`` but may only change through
  :mod:`app.services.lifecycle`, which writes a transition row for every change.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    AuditOutcome,
    IPKind,
    IssueKind,
    JobStatus,
    JobType,
    NodeStatus,
    OutboxStatus,
    ReconcileStatus,
    ReservationState,
    Severity,
    SnapshotStatus,
    VMStatus,
    VolumeStatus,
)


def enum_column(enum_type, length: int = 32, **kwargs: Any):  # noqa: ANN001, ANN201
    return Enum(
        enum_type,
        native_enum=False,
        length=length,
        values_callable=lambda items: [item.value for item in items],
        validate_strings=True,
        **kwargs,
    )


def _utcnow() -> datetime:
    return datetime.now(UTC)


def created_at_column() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )


def updated_at_column() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        server_default=func.now(),
        nullable=False,
    )


# --------------------------------------------------------------------- identity


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )
    quota: Mapped[Quota | None] = relationship(back_populates="organization", uselist=False)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rank: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    permissions: Mapped[list[Permission]] = relationship(
        secondary="role_permissions", back_populates="roles", lazy="selectin"
    )


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    roles: Mapped[list[Role]] = relationship(
        secondary="role_permissions", back_populates="permissions"
    )


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[int] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    user: Mapped[User] = relationship(back_populates="memberships")
    organization: Mapped[Organization] = relationship(back_populates="memberships")
    role: Mapped[Role] = relationship(lazy="selectin")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    family: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rotated_from: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = created_at_column()

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class APIKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    prefix: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_org_created", "organization_id", "created_at"),
        Index("ix_audit_resource", "resource_type", "resource_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), index=True
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64))
    outcome: Mapped[AuditOutcome] = mapped_column(
        enum_column(AuditOutcome), default=AuditOutcome.SUCCESS, nullable=False
    )
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    request_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = created_at_column()


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("organization_id", "endpoint", "key", name="uq_idempotency_scope"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    endpoint: Mapped[str] = mapped_column(String(120), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(20), default="in_progress", nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resource_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_column()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ------------------------------------------------------------------ infrastructure


class ComputeNode(Base):
    __tablename__ = "compute_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    region: Mapped[str] = mapped_column(String(50), default="eu-central", nullable=False)
    availability_zone: Mapped[str] = mapped_column(String(50), default="az-1", nullable=False)
    provider: Mapped[str] = mapped_column(String(30), default="mock", nullable=False)
    provider_node_ref: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[NodeStatus] = mapped_column(
        enum_column(NodeStatus), default=NodeStatus.ONLINE, nullable=False, index=True
    )
    total_vcpu: Mapped[int] = mapped_column(Integer, nullable=False)
    total_memory_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    total_storage_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_vcpu: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved_memory_mb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved_storage_gb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_schedulable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    @property
    def free_vcpu(self) -> int:
        return self.total_vcpu - self.reserved_vcpu

    @property
    def free_memory_mb(self) -> int:
        return self.total_memory_mb - self.reserved_memory_mb

    @property
    def free_storage_gb(self) -> int:
        return self.total_storage_gb - self.reserved_storage_gb

    @property
    def utilization(self) -> float:
        parts = []
        if self.total_vcpu:
            parts.append(self.reserved_vcpu / self.total_vcpu)
        if self.total_memory_mb:
            parts.append(self.reserved_memory_mb / self.total_memory_mb)
        if self.total_storage_gb:
            parts.append(self.reserved_storage_gb / self.total_storage_gb)
        return round(sum(parts) / len(parts), 4) if parts else 0.0


class VirtualMachine(Base):
    __tablename__ = "virtual_machines"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_vm_org_name"),
        Index("ix_vm_org_status", "organization_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    hostname: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[VMStatus] = mapped_column(
        enum_column(VMStatus), default=VMStatus.REQUESTED, nullable=False
    )
    vcpu: Mapped[int] = mapped_column(Integer, nullable=False)
    memory_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    disk_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    image: Mapped[str] = mapped_column(String(80), nullable=False)
    region: Mapped[str] = mapped_column(String(50), nullable=False)
    availability_zone: Mapped[str] = mapped_column(String(50), nullable=False)
    ssh_public_key: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    node_id: Mapped[int | None] = mapped_column(
        ForeignKey("compute_nodes.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(String(30), default="mock", nullable=False)
    provider_instance_id: Mapped[str | None] = mapped_column(String(120), index=True)
    public_ip: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    node: Mapped[ComputeNode | None] = relationship(lazy="selectin")
    transitions: Mapped[list[LifecycleTransition]] = relationship(
        back_populates="virtual_machine", cascade="all, delete-orphan"
    )
    reservations: Mapped[list[ResourceReservation]] = relationship(
        back_populates="virtual_machine", cascade="all, delete-orphan"
    )


class LifecycleTransition(Base):
    __tablename__ = "lifecycle_transitions"
    __table_args__ = (Index("ix_transition_vm_created", "virtual_machine_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    virtual_machine_id: Mapped[int] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[VMStatus | None] = mapped_column(enum_column(VMStatus))
    to_status: Mapped[VMStatus] = mapped_column(enum_column(VMStatus), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    error_detail: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_column()

    virtual_machine: Mapped[VirtualMachine] = relationship(back_populates="transitions")


class ResourceReservation(Base):
    __tablename__ = "resource_reservations"
    __table_args__ = (Index("ix_reservation_org_state", "organization_id", "state"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    virtual_machine_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="CASCADE"), index=True
    )
    node_id: Mapped[int | None] = mapped_column(
        ForeignKey("compute_nodes.id", ondelete="SET NULL"), index=True
    )
    vcpu: Mapped[int] = mapped_column(Integer, nullable=False)
    memory_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    disk_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[ReservationState] = mapped_column(
        enum_column(ReservationState), default=ReservationState.HELD, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()

    virtual_machine: Mapped[VirtualMachine | None] = relationship(back_populates="reservations")


class Quota(Base):
    __tablename__ = "quotas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    max_vms: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    max_vcpu: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    max_memory_mb: Mapped[int] = mapped_column(Integer, default=409_600, nullable=False)
    max_storage_gb: Mapped[int] = mapped_column(Integer, default=10_000, nullable=False)
    max_public_ips: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    max_active_jobs: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    used_vms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_vcpu: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_memory_mb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_storage_gb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_public_ips: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_active_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = updated_at_column()

    organization: Mapped[Organization] = relationship(back_populates="quota")


class ProvisioningJob(Base):
    __tablename__ = "provisioning_jobs"
    __table_args__ = (
        Index("ix_job_status_available", "status", "available_at"),
        Index("ix_job_org_created", "organization_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    virtual_machine_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="CASCADE"), index=True
    )
    job_type: Mapped[JobType] = mapped_column(enum_column(JobType), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus), default=JobStatus.QUEUED, nullable=False, index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    last_error: Mapped[str | None] = mapped_column(Text)
    available_at: Mapped[datetime] = created_at_column()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_column()

    attempts_history: Mapped[list[JobAttempt]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobAttempt.attempt_no"
    )


class JobAttempt(Base):
    __tablename__ = "job_attempts"
    __table_args__ = (UniqueConstraint("job_id", "attempt_no", name="uq_job_attempt"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("provisioning_jobs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[JobStatus] = mapped_column(enum_column(JobStatus), nullable=False)
    worker_id: Mapped[str | None] = mapped_column(String(80))
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = created_at_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    job: Mapped[ProvisioningJob] = relationship(back_populates="attempts_history")


class SimulatedInstance(Base):
    """The mock provider's "external world" state.

    Deliberately a separate table from ``virtual_machines``: reconciliation can
    then compare desired state against an observed-state store that the API
    never writes to directly. It is clearly the simulated provider, not real
    infrastructure.
    """

    __tablename__ = "simulated_instances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instance_ref: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    request_key: Mapped[str | None] = mapped_column(String(160), unique=True)
    node_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str] = mapped_column(String(30), default="running", nullable=False)
    vcpu: Mapped[int] = mapped_column(Integer, nullable=False)
    memory_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    disk_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    image: Mapped[str] = mapped_column(String(80), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()


# ---------------------------------------------------------------- networking


class Network(Base):
    __tablename__ = "networks"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_network_org_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    cidr: Mapped[str] = mapped_column(String(43), nullable=False)
    region: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    subnets: Mapped[list[Subnet]] = relationship(
        back_populates="network", cascade="all, delete-orphan"
    )


class Subnet(Base):
    __tablename__ = "subnets"
    __table_args__ = (UniqueConstraint("network_id", "cidr", name="uq_subnet_cidr"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    network_id: Mapped[int] = mapped_column(
        ForeignKey("networks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    cidr: Mapped[str] = mapped_column(String(43), nullable=False)
    gateway: Mapped[str | None] = mapped_column(String(43))
    created_at: Mapped[datetime] = created_at_column()

    network: Mapped[Network] = relationship(back_populates="subnets")
    allocations: Mapped[list[IPAllocation]] = relationship(
        back_populates="subnet", cascade="all, delete-orphan"
    )


class IPAllocation(Base):
    __tablename__ = "ip_allocations"
    __table_args__ = (
        UniqueConstraint("subnet_id", "ip_address", name="uq_ip_per_subnet"),
        Index("ix_ip_org_kind", "organization_id", "kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    subnet_id: Mapped[int] = mapped_column(
        ForeignKey("subnets.id", ondelete="CASCADE"), index=True, nullable=False
    )
    virtual_machine_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="SET NULL"), index=True
    )
    ip_address: Mapped[str] = mapped_column(String(43), nullable=False)
    kind: Mapped[IPKind] = mapped_column(
        enum_column(IPKind), default=IPKind.PRIVATE, nullable=False
    )
    created_at: Mapped[datetime] = created_at_column()

    subnet: Mapped[Subnet] = relationship(back_populates="allocations")


class SecurityGroup(Base):
    __tablename__ = "security_groups"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_security_group_org_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    rules: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()


# -------------------------------------------------------------------- storage


class Volume(Base):
    __tablename__ = "volumes"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_volume_org_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    size_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[VolumeStatus] = mapped_column(
        enum_column(VolumeStatus), default=VolumeStatus.AVAILABLE, nullable=False
    )
    node_id: Mapped[int | None] = mapped_column(ForeignKey("compute_nodes.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(30), default="mock", nullable=False)
    provider_volume_id: Mapped[str | None] = mapped_column(String(120))
    attached_vm_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    snapshots: Mapped[list[Snapshot]] = relationship(
        back_populates="volume", cascade="all, delete-orphan"
    )


class Snapshot(Base):
    __tablename__ = "snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    volume_id: Mapped[int] = mapped_column(
        ForeignKey("volumes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    size_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[SnapshotStatus] = mapped_column(
        enum_column(SnapshotStatus), default=SnapshotStatus.CREATING, nullable=False
    )
    provider_snapshot_id: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    volume: Mapped[Volume] = relationship(back_populates="snapshots")


# ------------------------------------------------------------- reconciliation


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[ReconcileStatus] = mapped_column(
        enum_column(ReconcileStatus), default=ReconcileStatus.RUNNING, nullable=False
    )
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resources_checked: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    discrepancy_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    autohealed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = created_at_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    issues: Mapped[list[ReconciliationIssue]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ReconciliationIssue(Base):
    __tablename__ = "reconciliation_issues"
    __table_args__ = (Index("ix_issue_kind_resolved", "kind", "resolved"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("reconciliation_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    virtual_machine_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[IssueKind] = mapped_column(enum_column(IssueKind), nullable=False)
    severity: Mapped[Severity] = mapped_column(
        enum_column(Severity), default=Severity.WARNING, nullable=False
    )
    provider_ref: Mapped[str | None] = mapped_column(String(120))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = created_at_column()

    run: Mapped[ReconciliationRun] = relationship(back_populates="issues")


# --------------------------------------------------------------------- outbox


class OutboxEvent(Base):
    """Transactional outbox: written in the same transaction as state changes,
    published by a dispatcher. Consumers must still be idempotent."""

    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_status_created", "status", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[OutboxStatus] = mapped_column(
        enum_column(OutboxStatus), default=OutboxStatus.PENDING, nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SystemSetting(Base):
    """Small key/value store for runtime-tunable operational settings."""

    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = updated_at_column()
