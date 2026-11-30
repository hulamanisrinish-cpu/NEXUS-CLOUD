"""Compute node, virtual machine, quota and job schemas."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import JobStatus, JobType, NodeStatus, ReservationState, VMStatus
from app.schemas.common import ORMModel

VM_NAME_PATTERN = re.compile(r"^[a-z]([a-z0-9-]{0,61}[a-z0-9])?$")
HOSTNAME_PATTERN = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9.-]{0,253}[a-zA-Z0-9])?$")
SSH_KEY_PATTERN = re.compile(
    r"^(ssh-(rsa|ed25519)|ecdsa-sha2-nistp(256|384|521)) [A-Za-z0-9+/=]+( .*)?$"
)
TAG_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9:_-]{0,31}$")

SUPPORTED_IMAGES = {
    "ubuntu-24.04",
    "ubuntu-22.04",
    "debian-12",
    "fedora-40",
    "rocky-9",
    "alpine-3.20",
    "windows-server-2022",
}
REGIONS = {"eu-central", "us-east", "us-west", "ap-south"}
AZ_PATTERN = re.compile(r"^az-[1-3]$")


# ------------------------------------------------------------------ compute nodes


class ComputeNodeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    region: str = Field(default="eu-central")
    availability_zone: str = Field(default="az-1")
    provider: str = Field(default="mock", max_length=30)
    provider_node_ref: str | None = Field(default=None, max_length=120)
    total_vcpu: int = Field(ge=1, le=4096)
    total_memory_mb: int = Field(ge=512, le=16_777_216)
    total_storage_gb: int = Field(ge=10, le=1_000_000)
    is_schedulable: bool = True

    @field_validator("region")
    @classmethod
    def _region(cls, value: str) -> str:
        if value not in REGIONS:
            raise ValueError(f"Unsupported region. Choose one of: {', '.join(sorted(REGIONS))}")
        return value

    @field_validator("availability_zone")
    @classmethod
    def _az(cls, value: str) -> str:
        if not AZ_PATTERN.match(value):
            raise ValueError("Availability zone must match az-1 .. az-3")
        return value


class ComputeNodeUpdate(BaseModel):
    status: NodeStatus | None = None
    is_schedulable: bool | None = None
    total_vcpu: int | None = Field(default=None, ge=1, le=4096)
    total_memory_mb: int | None = Field(default=None, ge=512)
    total_storage_gb: int | None = Field(default=None, ge=10)


class ComputeNodeRead(ORMModel):
    id: int
    name: str
    region: str
    availability_zone: str
    provider: str
    status: NodeStatus
    is_schedulable: bool
    total_vcpu: int
    total_memory_mb: int
    total_storage_gb: int
    reserved_vcpu: int
    reserved_memory_mb: int
    reserved_storage_gb: int
    free_vcpu: int
    free_memory_mb: int
    free_storage_gb: int
    utilization: float
    last_heartbeat_at: datetime | None = None
    created_at: datetime


# -------------------------------------------------------------------------- VMs


class VMCreate(BaseModel):
    name: str = Field(min_length=2, max_length=63)
    hostname: str | None = Field(default=None, max_length=253)
    vcpu: int = Field(ge=1, le=64)
    memory_mb: int = Field(ge=512, le=262_144)
    disk_gb: int = Field(ge=10, le=2048)
    image: str = Field(default="ubuntu-24.04")
    region: str = Field(default="eu-central")
    availability_zone: str = Field(default="az-1")
    ssh_public_key: str | None = Field(default=None, max_length=2000)
    tags: list[str] = []
    metadata: dict[str, Any] = {}
    count: int = Field(default=1, ge=1, le=10)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not VM_NAME_PATTERN.match(value):
            raise ValueError(
                "VM name must start with a letter, contain only lowercase letters, "
                "digits and hyphens, and end with an alphanumeric character."
            )
        return value

    @field_validator("hostname")
    @classmethod
    def _hostname(cls, value: str | None) -> str | None:
        if value is not None and not HOSTNAME_PATTERN.match(value):
            raise ValueError("Invalid hostname")
        return value

    @field_validator("image")
    @classmethod
    def _image(cls, value: str) -> str:
        if value not in SUPPORTED_IMAGES:
            raise ValueError(
                f"Unsupported image. Choose one of: {', '.join(sorted(SUPPORTED_IMAGES))}"
            )
        return value

    @field_validator("region")
    @classmethod
    def _region(cls, value: str) -> str:
        if value not in REGIONS:
            raise ValueError(f"Unsupported region. Choose one of: {', '.join(sorted(REGIONS))}")
        return value

    @field_validator("availability_zone")
    @classmethod
    def _az(cls, value: str) -> str:
        if not AZ_PATTERN.match(value):
            raise ValueError("Availability zone must match az-1 .. az-3")
        return value

    @field_validator("ssh_public_key")
    @classmethod
    def _ssh(cls, value: str | None) -> str | None:
        if value is not None and not SSH_KEY_PATTERN.match(value.strip()):
            raise ValueError("SSH key must be an OpenSSH public key (ssh-rsa/ssh-ed25519/ecdsa)")
        return value.strip() if value else value

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        if len(value) > 20:
            raise ValueError("At most 20 tags are allowed")
        for tag in value:
            if not TAG_PATTERN.match(tag):
                raise ValueError(f"Invalid tag: {tag}")
        return sorted(set(value))

    @field_validator("metadata")
    @classmethod
    def _metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 50:
            raise ValueError("At most 50 metadata entries are allowed")
        for key, item in value.items():
            if not key or len(key) > 64:
                raise ValueError("Metadata keys must be 1-64 characters")
            if isinstance(item, (dict, list)):
                raise ValueError("Metadata values must be scalars")
        return value

    @field_validator("memory_mb")
    @classmethod
    def _memory(cls, value: int) -> int:
        if value % 256 != 0:
            raise ValueError("Memory must be a multiple of 256 MB")
        return value


class VMUpdate(BaseModel):
    vcpu: int | None = Field(default=None, ge=1, le=64)
    memory_mb: int | None = Field(default=None, ge=512, le=262_144)
    disk_gb: int | None = Field(default=None, ge=10, le=2048)
    tags: list[str] | None = None
    metadata: dict[str, Any] | None = None

    @field_validator("memory_mb")
    @classmethod
    def _memory(cls, value: int | None) -> int | None:
        if value is not None and value % 256 != 0:
            raise ValueError("Memory must be a multiple of 256 MB")
        return value

    @model_validator(mode="after")
    def _at_least_one(self) -> VMUpdate:
        if all(
            getattr(self, field) is None
            for field in ("vcpu", "memory_mb", "disk_gb", "tags", "metadata")
        ):
            raise ValueError("At least one field must be provided")
        return self


class VMRead(ORMModel):
    id: int
    organization_id: int
    name: str
    hostname: str
    status: VMStatus
    vcpu: int
    memory_mb: int
    disk_gb: int
    image: str
    region: str
    availability_zone: str
    tags: list[str]
    metadata_json: dict[str, Any]
    node_id: int | None = None
    provider: str
    provider_instance_id: str | None = None
    public_ip: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class LifecycleTransitionRead(ORMModel):
    id: int
    from_status: VMStatus | None
    to_status: VMStatus
    reason: str | None
    error_detail: str | None
    actor_user_id: int | None
    created_at: datetime


class VMActionResponse(BaseModel):
    virtual_machine_id: int
    status: VMStatus
    job_id: int | None = None
    message: str


class VMCreateResponse(BaseModel):
    virtual_machines: list[VMRead]
    jobs: list[int]
    idempotent_replay: bool = False


class ReservationRead(ORMModel):
    id: int
    virtual_machine_id: int | None
    node_id: int | None
    vcpu: int
    memory_mb: int
    disk_gb: int
    state: ReservationState
    expires_at: datetime
    created_at: datetime


# ----------------------------------------------------------------------- quotas


class QuotaRead(ORMModel):
    max_vms: int
    max_vcpu: int
    max_memory_mb: int
    max_storage_gb: int
    max_public_ips: int
    max_active_jobs: int
    used_vms: int
    used_vcpu: int
    used_memory_mb: int
    used_storage_gb: int
    used_public_ips: int
    used_active_jobs: int
    updated_at: datetime


class QuotaUtilization(BaseModel):
    resource: str
    used: int
    limit: int
    utilization: float


class QuotaUpdate(BaseModel):
    max_vms: int | None = Field(default=None, ge=1, le=10_000)
    max_vcpu: int | None = Field(default=None, ge=1, le=100_000)
    max_memory_mb: int | None = Field(default=None, ge=512)
    max_storage_gb: int | None = Field(default=None, ge=10)
    max_public_ips: int | None = Field(default=None, ge=0, le=10_000)
    max_active_jobs: int | None = Field(default=None, ge=1, le=10_000)


# ------------------------------------------------------------------------- jobs


class JobAttemptRead(ORMModel):
    attempt_no: int
    status: JobStatus
    worker_id: str | None = None
    error: str | None = None
    duration_ms: int | None = None
    started_at: datetime
    finished_at: datetime | None = None


class JobRead(ORMModel):
    id: int
    organization_id: int
    virtual_machine_id: int | None
    job_type: JobType
    status: JobStatus
    attempts: int
    max_attempts: int
    last_error: str | None = None
    available_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class JobDetail(JobRead):
    attempts_history: list[JobAttemptRead] = []


# -------------------------------------------------------------------- scheduler


class SchedulerPreviewRequest(BaseModel):
    vcpu: int = Field(ge=1, le=64)
    memory_mb: int = Field(ge=512, le=262_144)
    disk_gb: int = Field(ge=10, le=2048)
    region: str = "eu-central"
    availability_zone: str = "az-1"
    strategy: str | None = None
    anti_affinity_tags: list[str] = []


class PlacementCandidate(BaseModel):
    node_id: int
    node_name: str
    score: float
    feasible: bool
    reason: str | None = None


class SchedulerDecisionRead(BaseModel):
    strategy: str
    selected_node_id: int | None
    selected_node_name: str | None
    score: float | None
    evaluated_nodes: int
    feasible_nodes: int
    latency_ms: float
    candidates: list[PlacementCandidate]


class SchedulerComparison(BaseModel):
    request: SchedulerPreviewRequest
    decisions: list[SchedulerDecisionRead]
    recommendation: str
