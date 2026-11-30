"""Idempotency-key behaviour for VM creation."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal
from app.models import IdempotencyRecord, ProvisioningJob, VirtualMachine
from tests.conftest import create_node, get_quota, register_tenant


async def test_repeated_request_returns_same_vm(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    key = f"idem-{uuid.uuid4().hex}"
    headers = {**tenant["headers"], "Idempotency-Key": key}

    first = await client.post("/api/v1/vms", headers=headers, json=vm_payload)
    assert first.status_code == 201, first.text
    vm_id = first.json()["virtual_machines"][0]["id"]
    assert first.json()["idempotent_replay"] is False

    second = await client.post("/api/v1/vms", headers=headers, json=vm_payload)
    assert second.status_code == 201
    assert second.json()["virtual_machines"][0]["id"] == vm_id
    assert second.json()["idempotent_replay"] is True

    async with AsyncSessionLocal() as session:
        vm_count = (
            await session.execute(select(func.count()).select_from(VirtualMachine))
        ).scalar_one()
        job_count = (
            await session.execute(select(func.count()).select_from(ProvisioningJob))
        ).scalar_one()
        record = (
            await session.execute(select(IdempotencyRecord).where(IdempotencyRecord.key == key))
        ).scalar_one()
    assert vm_count == 1
    assert job_count == 1
    assert record.state == "completed"

    quota = await get_quota(tenant)
    assert quota.used_vms == 1
    assert quota.used_vcpu == vm_payload["vcpu"]


async def test_same_key_with_different_body_conflicts(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    key = f"idem-{uuid.uuid4().hex}"
    headers = {**tenant["headers"], "Idempotency-Key": key}

    assert (await client.post("/api/v1/vms", headers=headers, json=vm_payload)).status_code == 201

    different = {**vm_payload, "vcpu": 4}
    response = await client.post("/api/v1/vms", headers=headers, json=different)
    assert response.status_code == 409
    assert "different request body" in response.json()["error"]["message"]


async def test_short_idempotency_key_is_rejected(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    response = await client.post(
        "/api/v1/vms",
        headers={**tenant["headers"], "Idempotency-Key": "short"},
        json=vm_payload,
    )
    assert response.status_code == 409
