"""Organizations, memberships, roles and API keys."""

from __future__ import annotations

from datetime import UTC
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_auth_context,
    require_org_permission,
    require_superuser,
)
from app.core.database import get_db
from app.core.errors import Conflict, NotFound, ValidationFailure
from app.core.rbac import ALL_PERMISSIONS
from app.models import APIKey, Membership, Organization, Quota, Role, User
from app.schemas.common import Message
from app.schemas.organizations import (
    APIKeyCreate,
    APIKeyCreated,
    APIKeyRead,
    MembershipCreate,
    MembershipRead,
    MembershipUpdate,
    OrganizationCreate,
    OrganizationRead,
    OrganizationUpdate,
    PermissionRead,
    RoleRead,
)
from app.services import audit
from app.services import auth as auth_service
from app.services.rbac import ensure_rbac_seeded, get_membership, role_permission_keys

router = APIRouter()


def _slugify(value: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in value.lower()).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug[:40].strip("-")


@router.get("", response_model=list[OrganizationRead])
async def list_organizations(
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    if ctx.user.is_superuser:
        rows = (
            await db.execute(
                select(Organization)
                .where(Organization.deleted_at.is_(None))
                .order_by(Organization.id)
            )
        ).scalars()
        return list(rows)
    rows = (
        await db.execute(
            select(Organization)
            .join(Membership, Membership.organization_id == Organization.id)
            .where(
                Membership.user_id == ctx.user.id,
                Organization.deleted_at.is_(None),
                Organization.is_active.is_(True),
            )
            .order_by(Organization.id)
        )
    ).scalars()
    return list(rows)


@router.post("", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    await ensure_rbac_seeded(db)
    slug = payload.slug or _slugify(payload.name)
    if (
        await db.execute(select(Organization).where(Organization.slug == slug))
    ).scalar_one_or_none():
        raise Conflict("That organization slug is already taken")
    organization = Organization(name=payload.name, slug=slug)
    db.add(organization)
    await db.flush()
    db.add(Quota(organization_id=organization.id))
    owner_role = (await db.execute(select(Role).where(Role.key == "org_owner"))).scalar_one()
    db.add(Membership(organization_id=organization.id, user_id=ctx.user.id, role_id=owner_role.id))
    audit.record(
        db,
        action="organization.created",
        resource_type="organization",
        resource_id=organization.id,
        organization_id=organization.id,
        actor_user_id=ctx.user.id,
        details={"slug": slug, "name": payload.name},
    )
    await db.commit()
    await db.refresh(organization)
    return organization


@router.get("/{org_id}", response_model=OrganizationRead)
async def get_organization(
    org_id: int,
    ctx: Annotated[AuthContext, Depends(require_org_permission("org:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    return await ctx.authorize_org(db, org_id, "org:read")


@router.patch("/{org_id}", response_model=OrganizationRead)
async def update_organization(
    org_id: int,
    payload: OrganizationUpdate,
    ctx: Annotated[AuthContext, Depends(require_org_permission("org:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    organization = await ctx.authorize_org(db, org_id, "org:manage")
    if payload.name is not None:
        organization.name = payload.name
    if payload.is_active is not None:
        organization.is_active = payload.is_active
    audit.record(
        db,
        action="organization.updated",
        resource_type="organization",
        resource_id=organization.id,
        organization_id=organization.id,
        actor_user_id=ctx.user.id,
        details=payload.model_dump(exclude_unset=True),
    )
    await db.commit()
    await db.refresh(organization)
    return organization


@router.get("/{org_id}/members", response_model=list[MembershipRead])
async def list_members(
    org_id: int,
    ctx: Annotated[AuthContext, Depends(require_org_permission("member:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    rows = (
        await db.execute(
            select(Membership, User, Role)
            .join(User, User.id == Membership.user_id)
            .join(Role, Role.id == Membership.role_id)
            .where(Membership.organization_id == org_id)
            .order_by(Membership.id)
        )
    ).all()
    return [
        MembershipRead(
            id=membership.id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=role.key,
            created_at=membership.created_at,
        )
        for membership, user, role in rows
    ]


@router.post(
    "/{org_id}/members", response_model=MembershipRead, status_code=status.HTTP_201_CREATED
)
async def add_member(
    org_id: int,
    payload: MembershipCreate,
    ctx: Annotated[AuthContext, Depends(require_org_permission("member:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    user = (
        await db.execute(select(User).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()
    if user is None:
        raise NotFound("No registered user with that email; they must register first")
    if await get_membership(db, organization_id=org_id, user_id=user.id):
        raise Conflict("User is already a member of this organization")
    role = (await db.execute(select(Role).where(Role.key == payload.role))).scalar_one_or_none()
    if role is None:
        raise ValidationFailure("Unknown role")
    membership = Membership(organization_id=org_id, user_id=user.id, role_id=role.id)
    db.add(membership)
    audit.record(
        db,
        action="member.added",
        resource_type="membership",
        resource_id=user.id,
        organization_id=org_id,
        actor_user_id=ctx.user.id,
        details={"email": user.email, "role": role.key},
    )
    await db.commit()
    await db.refresh(membership)
    return MembershipRead(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=role.key,
        created_at=membership.created_at,
    )


@router.patch("/{org_id}/members/{membership_id}", response_model=MembershipRead)
async def update_member(
    org_id: int,
    membership_id: int,
    payload: MembershipUpdate,
    ctx: Annotated[AuthContext, Depends(require_org_permission("member:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    membership = (
        await db.execute(
            select(Membership).where(
                Membership.id == membership_id, Membership.organization_id == org_id
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        raise NotFound("Membership not found")
    if membership.user_id == ctx.user.id and payload.role != "org_owner":
        raise Conflict("You cannot demote yourself; transfer ownership first")
    role = (await db.execute(select(Role).where(Role.key == payload.role))).scalar_one_or_none()
    if role is None:
        raise ValidationFailure("Unknown role")
    membership.role_id = role.id
    audit.record(
        db,
        action="member.role_changed",
        resource_type="membership",
        resource_id=membership.user_id,
        organization_id=org_id,
        actor_user_id=ctx.user.id,
        details={"role": role.key},
    )
    await db.commit()
    await db.refresh(membership)
    user = (await db.execute(select(User).where(User.id == membership.user_id))).scalar_one()
    return MembershipRead(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=role.key,
        created_at=membership.created_at,
    )


@router.delete("/{org_id}/members/{membership_id}", response_model=Message)
async def remove_member(
    org_id: int,
    membership_id: int,
    ctx: Annotated[AuthContext, Depends(require_org_permission("member:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    membership = (
        await db.execute(
            select(Membership).where(
                Membership.id == membership_id, Membership.organization_id == org_id
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        raise NotFound("Membership not found")
    if membership.role.key == "org_owner":
        owners = (
            (
                await db.execute(
                    select(Membership)
                    .join(Role, Role.id == Membership.role_id)
                    .where(Membership.organization_id == org_id, Role.key == "org_owner")
                )
            )
            .scalars()
            .all()
        )
        if len(owners) <= 1:
            raise Conflict("An organization must retain at least one owner")
    await db.delete(membership)
    audit.record(
        db,
        action="member.removed",
        resource_type="membership",
        resource_id=membership.user_id,
        organization_id=org_id,
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    return {"message": "Member removed"}


@router.get("/{org_id}/api-keys", response_model=list[APIKeyRead])
async def list_api_keys(
    org_id: int,
    ctx: Annotated[AuthContext, Depends(require_org_permission("apikey:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    rows = (
        await db.execute(select(APIKey).where(APIKey.organization_id == org_id).order_by(APIKey.id))
    ).scalars()
    return list(rows)


@router.post(
    "/{org_id}/api-keys", response_model=APIKeyCreated, status_code=status.HTTP_201_CREATED
)
async def create_api_key(
    org_id: int,
    payload: APIKeyCreate,
    ctx: Annotated[AuthContext, Depends(require_org_permission("apikey:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    api_key, plaintext = await auth_service.create_api_key(
        db,
        organization_id=org_id,
        user_id=ctx.user.id,
        name=payload.name,
        scopes=payload.scopes,
        expires_in_days=payload.expires_in_days,
    )
    data = APIKeyRead.model_validate(api_key).model_dump()
    data["key"] = plaintext
    return data


@router.delete("/{org_id}/api-keys/{key_id}", response_model=Message)
async def revoke_api_key(
    org_id: int,
    key_id: int,
    ctx: Annotated[AuthContext, Depends(require_org_permission("apikey:manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    api_key = (
        await db.execute(
            select(APIKey).where(APIKey.id == key_id, APIKey.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if api_key is None:
        raise NotFound("API key not found")
    from datetime import datetime

    api_key.revoked_at = datetime.now(UTC)
    audit.record(
        db,
        action="apikey.revoked",
        resource_type="api_key",
        resource_id=api_key.prefix,
        organization_id=org_id,
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    return {"message": "API key revoked"}


@router.get("/{org_id}/roles", response_model=list[RoleRead])
async def list_roles(
    org_id: int,
    ctx: Annotated[AuthContext, Depends(require_org_permission("member:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    roles = list((await db.execute(select(Role).order_by(Role.rank.desc()))).scalars())
    return [
        RoleRead(
            id=role.id,
            key=role.key,
            name=role.name,
            description=role.description,
            permissions=role_permission_keys(role),
        )
        for role in roles
        if role.key != "super_admin"
    ]


@router.get("/permissions/catalogue", response_model=list[PermissionRead])
async def permission_catalogue(
    _: Annotated[AuthContext, Depends(require_superuser())],
) -> Any:
    return [PermissionRead(key=key, description=value) for key, value in ALL_PERMISSIONS.items()]
