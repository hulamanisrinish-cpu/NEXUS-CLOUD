"""Storage schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import SnapshotStatus, VolumeStatus
from app.schemas.common import ORMModel


class VolumeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    size_gb: int = Field(ge=1, le=16_384)
    node_id: int | None = None


class VolumeRead(ORMModel):
    id: int
    organization_id: int
    name: str
    size_gb: int
    status: VolumeStatus
    node_id: int | None = None
    provider: str
    attached_vm_id: int | None = None
    created_at: datetime


class VolumeAttach(BaseModel):
    virtual_machine_id: int


class SnapshotCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class SnapshotRead(ORMModel):
    id: int
    organization_id: int
    volume_id: int
    name: str
    size_gb: int
    status: SnapshotStatus
    created_at: datetime
