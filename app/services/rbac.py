"""Role/permission catalogue management and membership lookups."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import ALL_PERMISSIONS, ROLE_DEFINITIONS
from app.models import Membership, Permission, Role, RolePermission, User


async def ensure_rbac_seeded(session: AsyncSession) -> None:
    """Idempotently create permissions and system roles."""
    existing_permissions = dict.fromkeys(
        (await session.execute(select(Permission.key))).scalars().all()
    )
    created_permissions: dict[str, Permission] = {}
    for key, description in ALL_PERMISSIONS.items():
        if key not in existing_permissions:
            permission = Permission(key=key, description=description)
            session.add(permission)
            created_permissions[key] = permission
    await session.flush()

    permissions = {
        permission.key: permission
        for permission in (await session.execute(select(Permission))).scalars().all()
    }

    roles = {role.key: role for role in (await session.execute(select(Role))).scalars().all()}
    for key, definition in ROLE_DEFINITIONS.items():
        role = roles.get(key)
        if role is None:
            role = Role(
                key=key,
                name=definition["name"],
                description=definition["description"],
                is_system=True,
                rank=definition["rank"],
            )
            session.add(role)
            roles[key] = role
    await session.flush()

    existing_links = {
        (role_id, permission_id)
        for role_id, permission_id in (
            await session.execute(select(RolePermission.role_id, RolePermission.permission_id))
        ).all()
    }
    for key, definition in ROLE_DEFINITIONS.items():
        role = roles[key]
        for permission_key in definition["permissions"]:
            if permission_key == "*":
                continue
            linked = permissions.get(permission_key)
            if linked and (role.id, linked.id) not in existing_links:
                session.add(RolePermission(role_id=role.id, permission_id=linked.id))
                existing_links.add((role.id, linked.id))
    await session.flush()


async def get_role(session: AsyncSession, key: str) -> Role | None:
    return (await session.execute(select(Role).where(Role.key == key))).scalar_one_or_none()


def role_permission_keys(role: Role) -> list[str]:
    if any(permission.key == "*" for permission in role.permissions):
        return sorted(ALL_PERMISSIONS)
    return sorted(permission.key for permission in role.permissions)


async def get_membership(
    session: AsyncSession, *, organization_id: int, user_id: int
) -> Membership | None:
    stmt = select(Membership).where(
        Membership.organization_id == organization_id, Membership.user_id == user_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_memberships(session: AsyncSession, user_id: int) -> list[Membership]:
    stmt = select(Membership).where(Membership.user_id == user_id)
    return list((await session.execute(stmt)).scalars().all())


async def list_users_with_roles(session: AsyncSession, organization_id: int) -> list[Membership]:
    stmt = select(Membership).where(Membership.organization_id == organization_id)
    return list((await session.execute(stmt)).scalars().all())


async def delete_membership(session: AsyncSession, membership: Membership) -> None:
    await session.execute(delete(Membership).where(Membership.id == membership.id))


def primary_role(user: User) -> str:
    return "super_admin" if user.is_superuser else "viewer"
