"""Authentication service: registration, tokens, rotation, API keys, resets."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import rowcount
from app.core.errors import Conflict, Unauthorized, ValidationFailure
from app.core.logging import get_logger
from app.core.security import (
    TokenError,
    create_token,
    decode_token,
    generate_api_key,
    hash_api_key,
    hash_password,
    hash_token,
    refresh_token_ttl,
    verify_password,
)
from app.models import (
    APIKey,
    Membership,
    Organization,
    PasswordResetToken,
    Quota,
    RefreshToken,
    Role,
    User,
)
from app.models.enums import AuditOutcome
from app.schemas.auth import RegisterRequest
from app.services import audit
from app.services.rbac import ensure_rbac_seeded, role_permission_keys

logger = get_logger("nexus.auth")

RESET_TOKEN_TTL_MINUTES = 30


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes for timezone-aware columns.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def create_user(
    session: AsyncSession, *, email: str, password: str, full_name: str, is_superuser: bool = False
) -> User:
    email = email.lower().strip()
    existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        raise Conflict("An account with this email already exists")
    user = User(
        email=email,
        full_name=full_name.strip(),
        hashed_password=hash_password(password),
        is_superuser=is_superuser,
    )
    session.add(user)
    await session.flush()
    return user


async def register(
    session: AsyncSession,
    data: RegisterRequest,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[User, Organization | None]:
    await ensure_rbac_seeded(session)
    user = await create_user(
        session, email=data.email, password=data.password, full_name=data.full_name
    )

    organization: Organization | None = None
    if data.organization_name:
        slug = data.organization_slug or _slugify(data.organization_name)
        clash = (
            await session.execute(select(Organization).where(Organization.slug == slug))
        ).scalar_one_or_none()
        if clash:
            raise Conflict("That organization slug is already taken")
        organization = Organization(name=data.organization_name.strip(), slug=slug)
        session.add(organization)
        await session.flush()
        session.add(Quota(organization_id=organization.id))
        owner_role = (
            await session.execute(select(Role).where(Role.key == "org_owner"))
        ).scalar_one()
        session.add(
            Membership(organization_id=organization.id, user_id=user.id, role_id=owner_role.id)
        )
        audit.record(
            session,
            action="organization.created",
            resource_type="organization",
            resource_id=organization.id,
            organization_id=organization.id,
            actor_user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"slug": organization.slug},
        )

    audit.record(
        session,
        action="user.registered",
        resource_type="user",
        resource_id=user.id,
        organization_id=organization.id if organization else None,
        actor_user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await session.commit()
    await session.refresh(user)
    return user, organization


def _slugify(value: str) -> str:
    slug = "".join(char if char.isalnum() else "-" for char in value.lower()).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    slug = slug[:40].strip("-")
    return slug or f"org-{uuid.uuid4().hex[:8]}"


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    user = (
        await session.execute(select(User).where(User.email == email.lower().strip()))
    ).scalar_one_or_none()
    if user is None:
        # Perform a dummy verification to keep timing broadly constant.
        verify_password(
            password,
            "$argon2id$v=19$m=65536,t=3,p=4$AAAAAAAAAAAAAAAAAAAAAA$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        )
        return None
    if not verify_password(password, user.hashed_password):
        audit.record(
            session,
            action="auth.login_failed",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            outcome=AuditOutcome.FAILURE,
        )
        await session.commit()
        return None
    if not user.is_active:
        return None
    user.last_login_at = _utcnow()
    await session.commit()
    return user


async def issue_tokens(
    session: AsyncSession,
    user: User,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
    family: str | None = None,
    rotated_from: str | None = None,
) -> dict[str, Any]:
    family = family or uuid.uuid4().hex
    # token_type values are JWT/OAuth claims, not credentials (bandit B105/B106 false positives).
    access_token, access_jti, _ = create_token(
        subject=str(user.id),
        token_type="access",  # nosec B106
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        extra={"email": user.email, "superuser": user.is_superuser},
    )
    refresh_token, refresh_jti, refresh_expires = create_token(
        subject=str(user.id),
        token_type="refresh",  # nosec B106
        expires_delta=refresh_token_ttl(),
        family=family,
    )
    session.add(
        RefreshToken(
            user_id=user.id,
            jti=refresh_jti,
            token_hash=hash_token(refresh_token),
            family=family,
            expires_at=refresh_expires,
            rotated_from=rotated_from,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    await session.commit()
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",  # nosec B105
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


async def refresh_tokens(
    session: AsyncSession,
    refresh_token: str,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    try:
        payload = decode_token(refresh_token, "refresh")
    except TokenError as exc:
        raise Unauthorized("Invalid refresh token") from exc

    record = (
        await session.execute(select(RefreshToken).where(RefreshToken.jti == payload["jti"]))
    ).scalar_one_or_none()
    if record is None or record.token_hash != hash_token(refresh_token):
        raise Unauthorized("Invalid refresh token")

    if record.revoked_at is not None:
        # Replay of a rotated token: revoke the whole family.
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family == record.family, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_utcnow())
        )
        audit.record(
            session,
            action="auth.refresh_reuse_detected",
            resource_type="user",
            resource_id=record.user_id,
            actor_user_id=record.user_id,
            outcome=AuditOutcome.DENIED,
            details={"family": record.family},
        )
        await session.commit()
        logger.warning("refresh_token_reuse", user_id=record.user_id, family=record.family)
        raise Unauthorized("Refresh token has already been used")

    if _as_utc(record.expires_at) <= _utcnow():
        raise Unauthorized("Refresh token expired")

    user = (
        await session.execute(select(User).where(User.id == record.user_id))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise Unauthorized("User is inactive")

    record.revoked_at = _utcnow()
    await session.flush()
    return await issue_tokens(
        session,
        user,
        ip_address=ip_address,
        user_agent=user_agent,
        family=record.family,
        rotated_from=record.jti,
    )


async def revoke_refresh_token(session: AsyncSession, refresh_token: str) -> bool:
    try:
        payload = decode_token(refresh_token, "refresh")
    except TokenError:
        return False
    record = (
        await session.execute(select(RefreshToken).where(RefreshToken.jti == payload["jti"]))
    ).scalar_one_or_none()
    if record is None or record.revoked_at is not None:
        return False
    record.revoked_at = _utcnow()
    await session.commit()
    return True


async def revoke_all_sessions(session: AsyncSession, user_id: int) -> int:
    result = await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_utcnow())
    )
    await session.commit()
    return rowcount(result)


async def request_password_reset(
    session: AsyncSession, email: str, *, ip_address: str | None = None
) -> str | None:
    user = (
        await session.execute(select(User).where(User.email == email.lower().strip()))
    ).scalar_one_or_none()
    if user is None:
        return None
    raw_token = secrets.token_urlsafe(32)
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=_utcnow() + timedelta(minutes=RESET_TOKEN_TTL_MINUTES),
        )
    )
    audit.record(
        session,
        action="auth.password_reset_requested",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        ip_address=ip_address,
    )
    await session.commit()
    return raw_token


async def confirm_password_reset(session: AsyncSession, token: str, new_password: str) -> None:
    record = (
        await session.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
        )
    ).scalar_one_or_none()
    if record is None or record.used_at is not None:
        raise ValidationFailure("Invalid or already used password reset token")
    if _as_utc(record.expires_at) <= _utcnow():
        raise ValidationFailure("Password reset token has expired")

    user = (await session.execute(select(User).where(User.id == record.user_id))).scalar_one()
    user.hashed_password = hash_password(new_password)
    record.used_at = _utcnow()
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_utcnow())
    )
    audit.record(
        session,
        action="auth.password_reset_completed",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
    )
    await session.commit()


async def create_api_key(
    session: AsyncSession,
    *,
    organization_id: int,
    user_id: int,
    name: str,
    scopes: list[str],
    expires_in_days: int | None,
) -> tuple[APIKey, str]:
    plaintext, prefix, key_hash = generate_api_key()
    api_key = APIKey(
        organization_id=organization_id,
        user_id=user_id,
        name=name,
        prefix=prefix,
        key_hash=key_hash,
        scopes=sorted(set(scopes)),
        expires_at=_utcnow() + timedelta(days=expires_in_days) if expires_in_days else None,
    )
    session.add(api_key)
    audit.record(
        session,
        action="apikey.created",
        resource_type="api_key",
        resource_id=prefix,
        organization_id=organization_id,
        actor_user_id=user_id,
        details={"name": name, "scopes": scopes},
    )
    await session.commit()
    await session.refresh(api_key)
    return api_key, plaintext


async def authenticate_api_key(session: AsyncSession, key: str) -> tuple[APIKey, User] | None:
    # Secrets are URL-safe base64 and may themselves contain underscores, so
    # split only twice: nxs_<prefix>_<secret>.
    parts = key.split("_", 2)
    if len(parts) != 3 or parts[0] != "nxs":
        return None
    prefix = f"{parts[0]}_{parts[1]}"
    api_key = (
        await session.execute(select(APIKey).where(APIKey.prefix == prefix))
    ).scalar_one_or_none()
    if api_key is None or api_key.revoked_at is not None:
        return None
    if api_key.expires_at is not None and _as_utc(api_key.expires_at) <= _utcnow():
        return None
    if not secrets.compare_digest(api_key.key_hash, hash_api_key(key)):
        return None
    user = (
        await session.execute(select(User).where(User.id == api_key.user_id))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        return None
    api_key.last_used_at = _utcnow()
    await session.commit()
    return api_key, user


def resolve_api_key_permissions(api_key: APIKey, role_permissions: list[str]) -> list[str]:
    if not api_key.scopes:
        return role_permissions
    return sorted(set(role_permissions) & set(api_key.scopes))


async def memberships_for_user(session: AsyncSession, user_id: int) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(Membership, Organization, Role)
            .join(Organization, Organization.id == Membership.organization_id)
            .join(Role, Role.id == Membership.role_id)
            .where(Membership.user_id == user_id)
        )
    ).all()
    result = []
    for _membership, organization, role in rows:
        result.append(
            {
                "organization_id": organization.id,
                "organization_name": organization.name,
                "organization_slug": organization.slug,
                "role": role.key,
                "permissions": role_permission_keys(role),
            }
        )
    return result
