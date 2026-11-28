"""Authentication endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_auth_context
from app.core.config import settings
from app.core.database import get_db
from app.core.errors import Unauthorized, ValidationFailure
from app.core.rate_limit import enforce
from app.core.security import (
    TokenError,
    access_token_ttl,
    decode_token,
    hash_password,
    verify_password,
)
from app.core.token_store import revoke as revoke_access_token
from app.models import RefreshToken
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    MembershipSummary,
    MeResponse,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordResetRequestResult,
    RefreshRequest,
    RegisterRequest,
    SessionInfo,
    TokenPair,
    UserRead,
    UserUpdate,
)
from app.schemas.common import Message
from app.services import audit
from app.services import auth as auth_service

router = APIRouter()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _limit(request: Request, scope: str, identity: str = "") -> None:
    await enforce(
        scope,
        f"{_client_ip(request)}:{identity}".strip(":"),
        settings.AUTH_RATE_LIMIT_PER_MINUTE,
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    """Register a user, optionally creating an organization they own."""
    await _limit(request, "auth:register", payload.email)
    user, _ = await auth_service.register(
        db,
        payload,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return user


@router.post("/login", response_model=TokenPair)
async def login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    await _limit(request, "auth:login", payload.email)
    user = await auth_service.authenticate(db, payload.email, payload.password)
    if user is None:
        raise Unauthorized("Incorrect email or password")
    tokens = await auth_service.issue_tokens(
        db,
        user,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return tokens


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    await _limit(request, "auth:refresh")
    return await auth_service.refresh_tokens(
        db,
        payload.refresh_token,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/logout", response_model=Message)
async def logout(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    payload: LogoutRequest | None = None,
    authorization: Annotated[str | None, Header()] = None,
) -> Any:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1]
        try:
            claims = decode_token(token, "access")
            await revoke_access_token(claims["jti"], datetime.fromtimestamp(claims["exp"], UTC))
        except TokenError:
            pass
    if payload and payload.refresh_token:
        await auth_service.revoke_refresh_token(db, payload.refresh_token)
    else:
        await auth_service.revoke_all_sessions(db, ctx.user.id)
    audit.record(
        db,
        action="auth.logout",
        resource_type="user",
        resource_id=ctx.user.id,
        organization_id=ctx.organization.id if ctx.organization else None,
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    return {"message": "Logged out"}


@router.get("/me", response_model=MeResponse)
async def me(
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    memberships = await auth_service.memberships_for_user(db, ctx.user.id)
    data = UserRead.model_validate(ctx.user).model_dump()
    data["memberships"] = [MembershipSummary(**item) for item in memberships]
    data["organization_id"] = ctx.organization.id if ctx.organization else None
    data["role"] = ctx.role_key
    data["permissions"] = ctx.permissions
    return data


@router.patch("/me", response_model=UserRead)
async def update_me(
    payload: UserUpdate,
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    if payload.full_name is not None:
        ctx.user.full_name = payload.full_name
    await db.commit()
    await db.refresh(ctx.user)
    return ctx.user


@router.post("/password", response_model=Message)
async def change_password(
    payload: PasswordChange,
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    if not verify_password(payload.current_password, ctx.user.hashed_password):
        raise ValidationFailure("Current password is incorrect")
    ctx.user.hashed_password = hash_password(payload.new_password)
    await auth_service.revoke_all_sessions(db, ctx.user.id)
    audit.record(
        db,
        action="auth.password_changed",
        resource_type="user",
        resource_id=ctx.user.id,
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    return {"message": "Password changed; all sessions revoked"}


@router.post("/password-reset/request", response_model=PasswordResetRequestResult)
async def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    await _limit(request, "auth:reset", payload.email)
    token = await auth_service.request_password_reset(
        db, payload.email, ip_address=_client_ip(request)
    )
    # The response is identical whether or not the account exists.
    return {
        "message": "If the account exists, a password reset token has been issued.",
        "reset_token": token if (token and settings.EXPOSE_RESET_TOKEN) else None,
    }


@router.post("/password-reset/confirm", response_model=Message)
async def confirm_password_reset(
    payload: PasswordResetConfirm,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    await _limit(request, "auth:reset-confirm")
    await auth_service.confirm_password_reset(db, payload.token, payload.new_password)
    return {"message": "Password has been reset; all sessions revoked"}


@router.get("/sessions", response_model=list[SessionInfo])
async def list_sessions(
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
    include_revoked: bool = Query(False),
) -> Any:
    stmt = select(RefreshToken).where(RefreshToken.user_id == ctx.user.id)
    if not include_revoked:
        stmt = stmt.where(RefreshToken.revoked_at.is_(None))
    rows = list((await db.execute(stmt.order_by(RefreshToken.created_at.desc()))).scalars())
    return [
        SessionInfo(
            id=row.id,
            jti=row.jti,
            created_at=row.created_at,
            expires_at=row.expires_at,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
        )
        for row in rows
    ]


@router.delete("/sessions", response_model=Message)
async def revoke_sessions(
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    count = await auth_service.revoke_all_sessions(db, ctx.user.id)
    return {"message": f"Revoked {count} refresh token(s)"}


@router.get("/access-token-ttl")
async def token_ttl() -> dict[str, int]:
    return {"expires_in_seconds": int(access_token_ttl().total_seconds())}
