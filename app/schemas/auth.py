"""Authentication and identity schemas."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import ORMModel

_PASSWORD_RULES = (
    # Bandit B105 false positive: this is a validation message, not a credential.
    "Password must be at least 10 characters and contain an uppercase letter, "  # nosec B105
    "a lowercase letter and a digit."
)
SLUG_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{1,38}[a-z0-9])?$")


def validate_password_strength(value: str) -> str:
    if len(value) < 10:
        raise ValueError(_PASSWORD_RULES)
    if len(value) > 128:
        raise ValueError("Password must be at most 128 characters.")
    if not any(c.islower() for c in value):
        raise ValueError(_PASSWORD_RULES)
    if not any(c.isupper() for c in value):
        raise ValueError(_PASSWORD_RULES)
    if not any(c.isdigit() for c in value):
        raise ValueError(_PASSWORD_RULES)
    return value


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)
    organization_name: str | None = Field(default=None, min_length=2, max_length=160)
    organization_slug: str | None = Field(default=None, min_length=3, max_length=40)

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("organization_slug")
    @classmethod
    def _slug(cls, value: str | None) -> str | None:
        if value is not None and not SLUG_PATTERN.match(value):
            raise ValueError("Slug must be 3-40 lowercase alphanumeric characters or hyphens.")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserRead(ORMModel):
    id: int
    email: EmailStr
    full_name: str
    is_active: bool
    is_superuser: bool
    last_login_at: datetime | None = None
    created_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _password(cls, value: str) -> str:
        return validate_password_strength(value)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetRequestResult(BaseModel):
    message: str
    reset_token: str | None = None


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _password(cls, value: str) -> str:
        return validate_password_strength(value)


class MembershipSummary(ORMModel):
    organization_id: int
    organization_name: str
    organization_slug: str
    role: str
    permissions: list[str]


class SessionInfo(ORMModel):
    id: int
    jti: str
    created_at: datetime
    expires_at: datetime
    ip_address: str | None = None
    user_agent: str | None = None
    current: bool = False


class MeResponse(UserRead):
    memberships: list[MembershipSummary] = []
    organization_id: int | None = None
    role: str | None = None
    permissions: list[str] = []
