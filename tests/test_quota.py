"""Quota enforcement and database-level concurrency tests."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.errors import QuotaExceeded
from app.models import ComputeNode, Quota
from app.services import quota as quota_service
from app.services import scheduler
from app.services.quota import QuotaRequest
from tests.conftest import create_node, get_quota, register_tenant, set_quota


async def test_quota_rejects_second_vm(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    await set_quota(tenant, max_vms=1)

    first = await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    assert first.status_code == 201

    second = await client.post(
        "/api/v1/vms",
        headers=tenant["headers"],
        json={**vm_payload, "name": "second-vm"},
    )
    assert second.status_code == 409
    body = second.json()
    assert body["error"]["code"] == "quota_exceeded"
    assert "vms" in body["error"]["details"]["limits"]

    quota = await get_quota(tenant)
    assert quota.used_vms == 1


async def test_quota_usage_endpoint(client):
    tenant = await register_tenant(client)
    usage = (await client.get("/api/v1/quotas/usage", headers=tenant["headers"])).json()
    resources = {item["resource"]: item for item in usage}
    assert resources["virtual machines"]["limit"] == 50
    assert resources["vCPU cores"]["used"] == 0


@pytest.mark.concurrency
async def test_concurrent_quota_reservations_cannot_oversubscribe(client):
    tenant = await register_tenant(client)
    org_id = tenant["organization_id"]
    await set_quota(tenant, max_vcpu=5)

    async with AsyncSessionLocal() as session:
        await quota_service.get_quota(session, org_id)
        await session.commit()

    async def attempt() -> bool:
        async with AsyncSessionLocal() as session:
            try:
                await quota_service.reserve(session, org_id, QuotaRequest(vcpu=1))
                await session.commit()
                return True
            except QuotaExceeded:
                await session.rollback()
                return False

    results = await asyncio.gather(*(attempt() for _ in range(8)))
    assert sum(results) == 5

    async with AsyncSessionLocal() as session:
        quota = (
            await session.execute(select(Quota).where(Quota.organization_id == org_id))
        ).scalar_one()
    assert quota.used_vcpu == 5


@pytest.mark.concurrency
async def test_concurrent_capacity_reservation_is_atomic(client):
    await register_tenant(client)
    node_id = await create_node(vcpu=2, memory_mb=4096, storage_gb=200)

    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()

    async def attempt() -> bool:
        async with AsyncSessionLocal() as session:
            current = (
                await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
            ).scalar_one()
            reserved = await scheduler.reserve_capacity(
                session,
                current,
                scheduler.PlacementRequest(
                    vcpu=1, memory_mb=512, disk_gb=10, region="eu-central", availability_zone="az-1"
                ),
            )
            await session.commit()
            return reserved

    results = await asyncio.gather(*(attempt() for _ in range(6)))
    assert sum(results) == 2

    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        assert node.reserved_vcpu == 2


async def test_quota_release_is_clamped_at_zero(client):
    tenant = await register_tenant(client)
    org_id = tenant["organization_id"]

    async with AsyncSessionLocal() as session:
        await quota_service.release(session, org_id, QuotaRequest(vcpu=10))
        await session.commit()
        quota = await quota_service.get_quota(session, org_id)
    assert quota.used_vcpu == 0


async def test_quota_allows_exact_limit(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    await set_quota(tenant, max_vcpu=4, max_vms=2)

    response = await client.post(
        "/api/v1/vms",
        headers=tenant["headers"],
        json={**vm_payload, "vcpu": 4, "memory_mb": 4096, "disk_gb": 40},
    )
    assert response.status_code == 201
    assert (await get_quota(tenant)).used_vcpu == 4
