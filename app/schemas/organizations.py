"""Organization, membership and API-key schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.rbac import ALL_PERMISSIONS, ROLE_DEFINITIONS
from app.schemas.auth import SLUG_PATTERN
from app.schemas.common import ORMModel


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str | None = Field(default=None, min_length=3, max_length=40)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str | None) -> str | None:
        if value is not None and not SLUG_PATTERN.match(value):
            raise ValueError("Slug must be 3-40 lowercase alphanumeric characters or hyphens.")
        return value


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    is_active: bool | None = None


class OrganizationRead(ORMModel):
    id: int
    name: str
    slug: str
    is_active: bool
    created_at: datetime


class RoleRead(ORMModel):
    id: int
    key: str
    name: str
    description: str
    permissions: list[str] = []


class PermissionRead(BaseModel):
    key: str
    description: str


class MembershipCreate(BaseModel):
    email: EmailStr
    role: str = "viewer"

    @field_validator("role")
    @classmethod
    def _role(cls, value: str) -> str:
        if value not in ROLE_DEFINITIONS:
            raise ValueError(f"Unknown role. Valid roles: {', '.join(ROLE_DEFINITIONS)}")
        if value == "super_admin":
            raise ValueError(
                "The super administrator role is a platform role and cannot be granted."
            )
        return value


class MembershipUpdate(BaseModel):
    role: str

    @field_validator("role")
    @classmethod
    def _role(cls, value: str) -> str:
        if value not in ROLE_DEFINITIONS or value == "super_admin":
            raise ValueError("Invalid or non-grantable role")
        return value


class MembershipRead(ORMModel):
    id: int
    user_id: int
    email: str
    full_name: str
    role: str
    created_at: datetime


class APIKeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = []
    expires_in_days: int | None = Field(default=None, ge=1, le=365)

    @field_validator("scopes")
    @classmethod
    def _scopes(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(ALL_PERMISSIONS))
        if unknown:
            raise ValueError(f"Unknown scopes: {', '.join(unknown)}")
        return value


class APIKeyRead(ORMModel):
    id: int
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None = None
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class APIKeyCreated(APIKeyRead):
    key: str
