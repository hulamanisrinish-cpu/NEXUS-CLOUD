"""Deterministic demo dataset for local development and screenshots.

Run with ``python -m app.seed``. The dataset is clearly demo data: the mock
provider is used, and the dashboard labels it as simulated infrastructure.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base, engine
from app.models import (
    ComputeNode,
    Membership,
    Network,
    Organization,
    Quota,
    Role,
    Subnet,
    User,
    Volume,
)
from app.models.enums import NodeStatus
from app.schemas.infrastructure import VMCreate
from app.services import quota as quota_service
from app.services.auth import create_user
from app.services.provisioning import create_vms
from app.services.rbac import ensure_rbac_seeded
from app.worker.runner import drain_queue

DEMO_USERS = [
    ("admin@nexuscloud.dev", "NexusAdmin123!", "Platform Administrator", True),
    ("owner@acme.dev", "NexusDemo123!", "Avery Owner", False),
    ("ops@acme.dev", "NexusDemo123!", "Riley Operator", False),
    ("viewer@acme.dev", "NexusDemo123!", "Sam Viewer", False),
]


async def seed() -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        await ensure_rbac_seeded(session)
        await session.commit()

        organization = (
            await session.execute(select(Organization).where(Organization.slug == "acme-cloud"))
        ).scalar_one_or_none()

        if organization is None:
            organization = Organization(name="Acme Cloud", slug="acme-cloud")
            session.add(organization)
            await session.flush()
            session.add(Quota(organization_id=organization.id))
            await session.commit()

        roles = {role.key: role for role in (await session.execute(select(Role))).scalars()}

        for email, password, full_name, is_superuser in DEMO_USERS:
            user = (
                await session.execute(select(User).where(User.email == email))
            ).scalar_one_or_none()
            if user is None:
                user = await create_user(
                    session,
                    email=email,
                    password=password,
                    full_name=full_name,
                    is_superuser=is_superuser,
                )
                await session.commit()
            if not is_superuser:
                membership = (
                    await session.execute(
                        select(Membership).where(
                            Membership.user_id == user.id,
                            Membership.organization_id == organization.id,
                        )
                    )
                ).scalar_one_or_none()
                if membership is None:
                    role_key = (
                        "org_owner"
                        if email.startswith("owner")
                        else ("infra_operator" if email.startswith("ops") else "viewer")
                    )
                    session.add(
                        Membership(
                            organization_id=organization.id,
                            user_id=user.id,
                            role_id=roles[role_key].id,
                        )
                    )
                    await session.commit()

        node_specs = [
            ("prod-eu-01", "eu-central", "az-1", 64, 262_144, 4000),
            ("prod-eu-02", "eu-central", "az-2", 32, 131_072, 2000),
            ("prod-us-01", "us-east", "az-1", 48, 196_608, 3000),
        ]
        for name, region, az, vcpu, memory, storage in node_specs:
            existing = (
                await session.execute(select(ComputeNode).where(ComputeNode.name == name))
            ).scalar_one_or_none()
            if existing is None:
                session.add(
                    ComputeNode(
                        name=name,
                        region=region,
                        availability_zone=az,
                        provider="mock",
                        provider_node_ref=name,
                        status=NodeStatus.ONLINE,
                        total_vcpu=vcpu,
                        total_memory_mb=memory,
                        total_storage_gb=storage,
                        last_heartbeat_at=datetime.now(UTC),
                    )
                )
        await session.commit()

        network = (
            await session.execute(
                select(Network).where(
                    Network.organization_id == organization.id, Network.name == "acme-private"
                )
            )
        ).scalar_one_or_none()
        if network is None:
            network = Network(
                organization_id=organization.id,
                name="acme-private",
                cidr="10.40.0.0/16",
                region="eu-central",
                description="Primary private network",
            )
            session.add(network)
            await session.flush()
            session.add(
                Subnet(
                    network_id=network.id,
                    organization_id=organization.id,
                    name="acme-apps",
                    cidr="10.40.10.0/24",
                    gateway="10.40.10.1",
                )
            )
            await session.commit()

        volume = (
            await session.execute(
                select(Volume).where(
                    Volume.organization_id == organization.id, Volume.name == "acme-data"
                )
            )
        ).scalar_one_or_none()
        if volume is None:
            volume = Volume(
                organization_id=organization.id,
                name="acme-data",
                size_gb=512,
                provider="mock",
                provider_volume_id="vol-demo00000001",
            )
            session.add(volume)
            await quota_service.reserve(
                session, organization.id, quota_service.QuotaRequest(disk_gb=512)
            )
            await session.commit()

        existing_vms = (
            await session.execute(select(Quota).where(Quota.organization_id == organization.id))
        ).scalar_one()
        if existing_vms.used_vms == 0:
            owner = (
                await session.execute(select(User).where(User.email == "owner@acme.dev"))
            ).scalar_one()
            for spec in (
                VMCreate(
                    name="web-frontend-01",
                    vcpu=4,
                    memory_mb=8192,
                    disk_gb=80,
                    image="ubuntu-24.04",
                    region="eu-central",
                    availability_zone="az-1",
                    tags=["web", "production"],
                ),
                VMCreate(
                    name="api-backend-01",
                    vcpu=8,
                    memory_mb=16384,
                    disk_gb=160,
                    image="debian-12",
                    region="eu-central",
                    availability_zone="az-2",
                    tags=["api", "production"],
                ),
                VMCreate(
                    name="worker-batch-01",
                    vcpu=2,
                    memory_mb=4096,
                    disk_gb=60,
                    image="fedora-40",
                    region="us-east",
                    availability_zone="az-1",
                    tags=["batch"],
                ),
            ):
                await create_vms(
                    session,
                    organization_id=organization.id,
                    actor_user_id=owner.id,
                    payload=spec,
                )
            await drain_queue()

        await session.commit()

    print("Demo data ready.")
    print("  Platform admin : admin@nexuscloud.dev / NexusAdmin123!")
    print("  Org owner      : owner@acme.dev      / NexusDemo123!")
    print("  Operator       : ops@acme.dev        / NexusDemo123!")
    print("  Viewer         : viewer@acme.dev     / NexusDemo123!")
    print(f"  Provider       : {settings.PROVIDER} (simulated infrastructure)")


if __name__ == "__main__":
    asyncio.run(seed())
