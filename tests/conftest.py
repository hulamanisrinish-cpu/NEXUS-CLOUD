"""Test harness.

Tests run against a real database (SQLite by default so the suite is
self-contained; CI also runs the explicit PostgreSQL job). They exercise the
real ASGI application through HTTPX, the real services, and the mock
infrastructure provider — nothing is stubbed out except the Proxmox HTTP
transport, which has its own adapter tests.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

os.environ.setdefault("ENVIRONMENT", "test")
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["LOG_JSON"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "true"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["PROVISIONING_MODE"] = "inline"
os.environ["PROVIDER"] = "mock"
os.environ["EXPOSE_RESET_TOKEN"] = "true"
os.environ["PROVISIONING_RETRY_BASE_SECONDS"] = "0"
os.environ["PROVISIONING_JOB_TIMEOUT_SECONDS"] = "30"

# An externally supplied DATABASE_URL wins, so the CI PostgreSQL matrix entry really
# exercises PostgreSQL. Otherwise the suite gets a throwaway SQLite file.
if not os.environ.get("DATABASE_URL"):
    _DB_DIR = Path(tempfile.mkdtemp(prefix="nexus-tests-"))
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_DB_DIR / 'test.db').as_posix()}"

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.rate_limit import reset as reset_rate_limiter  # noqa: E402
from app.core.token_store import clear_local  # noqa: E402
from app.main import app  # noqa: E402
from app.models import APIKey, ComputeNode, Membership, Organization, Quota, Role, User  # noqa: E402
from app.models.enums import NodeStatus  # noqa: E402
from app.services import quota as quota_service  # noqa: E402
from app.services.auth import create_user, issue_tokens  # noqa: E402
from app.services.rbac import ensure_rbac_seeded  # noqa: E402

pytest_plugins: list[str] = []


@pytest_asyncio.fixture(autouse=True)
async def database():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as session:
        await ensure_rbac_seeded(session)
        await session.commit()
    await clear_local()
    await reset_rate_limiter()
    yield


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _login(client: AsyncClient, email: str, password: str) -> dict:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


async def register_tenant(
    client: AsyncClient,
    *,
    slug: str | None = None,
    email: str | None = None,
    password: str = "NexusTest123!",
    org_name: str | None = None,
) -> dict:
    slug = slug or f"org-{uuid.uuid4().hex[:8]}"
    email = email or f"owner-{uuid.uuid4().hex[:8]}@example.com"
    org_name = org_name or f"Org {slug}"
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Test Owner",
            "organization_name": org_name,
            "organization_slug": slug,
        },
    )
    assert response.status_code == 201, response.text
    tokens = await _login(client, email, password)

    async with AsyncSessionLocal() as session:
        organization = (
            await session.execute(select(Organization).where(Organization.slug == slug))
        ).scalar_one()
        user = (await session.execute(select(User).where(User.email == email))).scalar_one()
        membership = (
            await session.execute(
                select(Membership).where(
                    Membership.organization_id == organization.id, Membership.user_id == user.id
                )
            )
        ).scalar_one()

    return {
        "email": email,
        "password": password,
        "user_id": user.id,
        "organization_id": organization.id,
        "slug": slug,
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "membership_id": membership.id,
        "headers": {
            "Authorization": f"Bearer {tokens['access_token']}",
            "X-Organization-Id": str(organization.id),
        },
    }


async def add_member(client: AsyncClient, tenant: dict, *, email: str, role: str) -> dict:
    """Register a user and add them to an existing tenant."""
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "NexusTest123!",
            "full_name": f"{role} user",
        },
    )
    assert response.status_code == 201, response.text
    tokens = await _login(client, email, "NexusTest123!")
    auth_only = {"Authorization": f"Bearer {tokens['access_token']}"}
    headers = {**auth_only, "X-Organization-Id": str(tenant["organization_id"])}
    me = await client.get("/api/v1/auth/me", headers=auth_only)
    user_id = me.json()["id"]
    invite = await client.post(
        f"/api/v1/organizations/{tenant['organization_id']}/members",
        headers=tenant["headers"],
        json={"email": email, "role": role},
    )
    assert invite.status_code == 201, invite.text
    return {
        "email": email,
        "password": "NexusTest123!",
        "user_id": user_id,
        "headers": headers,
        "membership_id": invite.json()["id"],
    }


async def create_superuser(email: str | None = None, password: str = "NexusAdmin123!") -> dict:
    email = email or f"admin-{uuid.uuid4().hex[:8]}@example.com"
    async with AsyncSessionLocal() as session:
        user = await create_user(
            session, email=email, password=password, full_name="Platform Admin", is_superuser=True
        )
        await session.commit()
        tokens = await issue_tokens(session, user)
        user_id = user.id
    return {
        "email": email,
        "password": password,
        "user_id": user_id,
        "headers": {"Authorization": f"Bearer {tokens['access_token']}"},
    }


async def create_node(
    *,
    name: str | None = None,
    region: str = "eu-central",
    availability_zone: str = "az-1",
    vcpu: int = 64,
    memory_mb: int = 262_144,
    storage_gb: int = 4000,
    status: NodeStatus = NodeStatus.ONLINE,
) -> int:
    name = name or f"node-{uuid.uuid4().hex[:6]}"
    async with AsyncSessionLocal() as session:
        node = ComputeNode(
            name=name,
            region=region,
            availability_zone=availability_zone,
            provider="mock",
            provider_node_ref=name,
            status=status,
            total_vcpu=vcpu,
            total_memory_mb=memory_mb,
            total_storage_gb=storage_gb,
        )
        session.add(node)
        await session.commit()
        return node.id


async def set_quota(tenant: dict, **limits: int) -> None:
    async with AsyncSessionLocal() as session:
        await quota_service.update_limits(session, tenant["organization_id"], limits)
        await session.commit()


async def get_quota(tenant: dict) -> Quota:
    async with AsyncSessionLocal() as session:
        return await quota_service.get_quota(session, tenant["organization_id"])


@pytest.fixture
def vm_payload() -> dict:
    return {
        "name": f"vm-{uuid.uuid4().hex[:6]}",
        "vcpu": 2,
        "memory_mb": 2048,
        "disk_gb": 40,
        "image": "ubuntu-24.04",
        "region": "eu-central",
        "availability_zone": "az-1",
        "tags": ["test"],
    }


def auth_headers(tenant: dict) -> dict:
    return dict(tenant["headers"])


def settings_override(**values):
    """Context-manager-free helper: caller restores with the returned dict."""
    previous = {}
    for key, value in values.items():
        previous[key] = getattr(settings, key)
        setattr(settings, key, value)
    return previous


__all__ = [
    "APIKey",
    "Role",
    "add_member",
    "auth_headers",
    "client",
    "create_node",
    "create_superuser",
    "get_quota",
    "register_tenant",
    "set_quota",
    "settings_override",
]
