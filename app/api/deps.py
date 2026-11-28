"""Authentication and authorization dependencies.

Two credential types are accepted:

* ``Authorization: Bearer <jwt>``  — short-lived access token
* ``X-API-Key: nxs_...``            — organization-scoped API key

The organization is selected with ``X-Organization-Id``. A user with exactly
one membership may omit it. Super administrators may act platform-wide.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import (
    Forbidden,
    NotFound,
    ProviderUnavailable,
    Unauthorized,
    ValidationFailure,
)
from app.core.logging import get_logger, org_id_var, user_id_var
from app.core.rbac import ROLE_DEFINITIONS
from app.core.security import TokenError, decode_token
from app.core.token_store import TokenStoreUnavailable, is_revoked
from app.models import APIKey, Membership, Organization, Role, User
from app.services import auth as auth_service
from app.services.rbac import get_membership, role_permission_keys

logger = get_logger("nexus.api.auth")


@dataclass(slots=True)
class AuthContext:
    user: User
    organization: Organization | None
    membership: Membership | None
    role_key: str | None
    permissions: list[str]
    api_key: APIKey | None = None

    @property
    def organization_id(self) -> int:
        if self.organization is None:
            raise ValidationFailure(
                "Select an organization with the X-Organization-Id header",
                details={"header": "X-Organization-Id"},
            )
        return self.organization.id

    @property
    def is_superuser(self) -> bool:
        return self.user.is_superuser

    def require(self, permission: str) -> None:
        if "*" in self.permissions or permission in self.permissions:
            return
        raise Forbidden(
            "You do not have permission to perform this action",
            details={"required_permission": permission},
        )

    async def authorize_org(
        self, session: AsyncSession, organization_id: int, permission: str
    ) -> Organization:
        organization = (
            await session.execute(
                select(Organization).where(
                    Organization.id == organization_id, Organization.deleted_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        if organization is None:
            raise NotFound("Organization not found")

        if self.user.is_superuser:
            self.require(permission)
            return organization

        membership = await get_membership(
            session, organization_id=organization_id, user_id=self.user.id
        )
        if membership is None:
            # Never reveal whether another tenant's organization exists.
            raise NotFound("Organization not found")

        role_key = membership.role.key
        permissions = role_permission_keys(membership.role)
        if self.api_key is not None:
            permissions = auth_service.resolve_api_key_permissions(self.api_key, permissions)
        if permission not in permissions:
            raise Forbidden(
                "You do not have permission to perform this action",
                details={"required_permission": permission, "role": role_key},
            )
        if self.api_key is not None and self.api_key.organization_id != organization_id:
            raise Forbidden("API key is scoped to a different organization")
        return organization


async def _resolve_organization(
    session: AsyncSession,
    user: User,
    organization_header: str | None,
) -> tuple[Organization | None, Membership | None, Role | None]:
    if organization_header:
        try:
            organization_id = int(organization_header)
        except ValueError as exc:
            raise ValidationFailure("X-Organization-Id must be an integer") from exc
        organization = (
            await session.execute(
                select(Organization).where(
                    Organization.id == organization_id, Organization.deleted_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        if organization is None:
            raise NotFound("Organization not found")
        membership = await get_membership(
            session, organization_id=organization_id, user_id=user.id
        )
        if membership is None and not user.is_superuser:
            raise NotFound("Organization not found")
        return organization, membership, membership.role if membership else None

    if user.is_superuser:
        return None, None, None

    memberships = list(
        (
            await session.execute(select(Membership).where(Membership.user_id == user.id))
        )
        .scalars()
        .all()
    )
    if len(memberships) == 1:
        membership = memberships[0]
        organization = (
            await session.execute(
                select(Organization).where(Organization.id == membership.organization_id)
            )
        ).scalar_one()
        return organization, membership, membership.role
    if not memberships:
        return None, None, None
    raise ValidationFailure(
        "You belong to multiple organizations; set the X-Organization-Id header",
        details={"organizations": [m.organization_id for m in memberships]},
    )


async def get_auth_context(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
    x_organization_id: Annotated[str | None, Header()] = None,
) -> AuthContext:
    api_key: APIKey | None = None
    user: User | None = None

    if x_api_key:
        authenticated = await auth_service.authenticate_api_key(db, x_api_key)
        if authenticated is None:
            raise Unauthorized("Invalid API key")
        api_key, user = authenticated
        if x_organization_id and int(api_key.organization_id) != int(x_organization_id or 0):
            raise Forbidden("API key is scoped to a different organization")
    elif authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise Unauthorized("Invalid authorization header")
        try:
            payload = decode_token(token, "access")
        except TokenError as exc:
            raise Unauthorized(str(exc)) from exc
        try:
            if await is_revoked(payload["jti"]):
                raise Unauthorized("Access token has been revoked")
        except TokenStoreUnavailable as exc:
            raise ProviderUnavailable(
                "Authentication revocation store is unavailable"
            ) from exc
        user = (
            await db.execute(select(User).where(User.id == int(payload["sub"])))
        ).scalar_one_or_none()
        if user is None or not user.is_active:
            raise Unauthorized("User is inactive or no longer exists")
    else:
        raise Unauthorized("Authentication required")

    organization, membership, role = await _resolve_organization(db, user, x_organization_id)

    if api_key is not None:
        if organization is None:
            organization = (
                await db.execute(
                    select(Organization).where(Organization.id == api_key.organization_id)
                )
            ).scalar_one()
        key_membership = await get_membership(
            db, organization_id=organization.id, user_id=user.id
        )
        if key_membership is None:
            raise Forbidden("API key owner is not a member of this organization")
        membership = key_membership
        role = key_membership.role

    role_key: str | None
    if user.is_superuser:
        permissions = sorted(ROLE_DEFINITIONS["org_owner"]["permissions"])
        role_key = "super_admin"
    else:
        permissions = role_permission_keys(role) if role else []
        role_key = role.key if role else None

    if api_key is not None:
        permissions = auth_service.resolve_api_key_permissions(api_key, permissions)

    request.state.user_id = user.id
    request.state.organization_id = organization.id if organization else None
    user_id_var.set(str(user.id))
    if organization:
        org_id_var.set(str(organization.id))

    return AuthContext(
        user=user,
        organization=organization,
        membership=membership,
        role_key=role_key,
        permissions=permissions,
        api_key=api_key,
    )


def require_permission(permission: str):  # noqa: ANN201
    async def dependency(
        ctx: Annotated[AuthContext, Depends(get_auth_context)],
    ) -> AuthContext:
        ctx.require(permission)
        if ctx.organization is None and not ctx.user.is_superuser:
            raise Forbidden("No organization context for this request")
        return ctx

    return dependency


def require_org_permission(permission: str):  # noqa: ANN201
    """For routes whose path contains ``org_id``."""

    async def dependency(
        org_id: int,
        ctx: Annotated[AuthContext, Depends(get_auth_context)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> AuthContext:
        await ctx.authorize_org(db, org_id, permission)
        return ctx

    return dependency


def require_superuser():  # noqa: ANN201
    async def dependency(
        ctx: Annotated[AuthContext, Depends(get_auth_context)],
    ) -> AuthContext:
        if not ctx.user.is_superuser:
            raise Forbidden("Platform administrator privileges required")
        return ctx

    return dependency
