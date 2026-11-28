"""VM lifecycle, provisioning and state-machine tests."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models import ComputeNode, ProvisioningJob, ResourceReservation, VirtualMachine
from app.models.enums import JobStatus, ReservationState, VMStatus
from app.services import lifecycle
from app.services.lifecycle import LifecycleError
from app.worker.runner import drain_queue
from tests.conftest import create_node, get_quota, register_tenant


async def test_create_provision_and_inspect(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)

    created = await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    assert created.status_code == 201, created.text
    body = created.json()
    vm = body["virtual_machines"][0]
    assert vm["status"] == VMStatus.QUEUED.value
    assert body["jobs"]

    await drain_queue()

    detail = await client.get(f"/api/v1/vms/{vm['id']}", headers=tenant["headers"])
    assert detail.status_code == 200
    provisioned = detail.json()
    assert provisioned["status"] == VMStatus.RUNNING.value
    assert provisioned["provider_instance_id"].startswith("mock-")
    assert provisioned["public_ip"].startswith("203.0.113.")

    activity = await client.get(f"/api/v1/vms/{vm['id']}/activity", headers=tenant["headers"])
    states = [item["to_status"] for item in activity.json()]
    assert states == ["requested", "queued", "provisioning", "running"]

    async with AsyncSessionLocal() as session:
        reservation = (
            await session.execute(
                select(ResourceReservation).where(
                    ResourceReservation.virtual_machine_id == vm["id"]
                )
            )
        ).scalar_one()
        assert reservation.state == ReservationState.COMMITTED

    quota = await get_quota(tenant)
    assert quota.used_vms == 1
    assert quota.used_vcpu == vm_payload["vcpu"]


async def test_power_actions_and_delete_release_capacity(client, vm_payload):
    node_id = await create_node()
    tenant = await register_tenant(client)
    vm = (
        await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    ).json()["virtual_machines"][0]
    await drain_queue()

    stop = await client.post(
        f"/api/v1/vms/{vm['id']}/actions/stop", headers=tenant["headers"]
    )
    assert stop.status_code == 200, stop.text
    await drain_queue()
    assert (
        await client.get(f"/api/v1/vms/{vm['id']}", headers=tenant["headers"])
    ).json()["status"] == "stopped"

    start = await client.post(
        f"/api/v1/vms/{vm['id']}/actions/start", headers=tenant["headers"]
    )
    assert start.status_code == 200
    await drain_queue()
    assert (
        await client.get(f"/api/v1/vms/{vm['id']}", headers=tenant["headers"])
    ).json()["status"] == "running"

    delete = await client.delete(f"/api/v1/vms/{vm['id']}", headers=tenant["headers"])
    assert delete.status_code == 200
    await drain_queue()

    gone = await client.get(f"/api/v1/vms/{vm['id']}", headers=tenant["headers"])
    assert gone.status_code == 404

    quota = await get_quota(tenant)
    assert quota.used_vms == 0
    assert quota.used_vcpu == 0
    assert quota.used_storage_gb == 0

    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        assert node.reserved_vcpu == 0
        assert node.reserved_memory_mb == 0
        reservation = (
            await session.execute(
                select(ResourceReservation).where(
                    ResourceReservation.virtual_machine_id == vm["id"]
                )
            )
        ).scalar_one()
        assert reservation.state == ReservationState.RELEASED


async def test_invalid_power_action_is_rejected(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    vm = (
        await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    ).json()["virtual_machines"][0]
    await drain_queue()

    # Already running: stop then stop again fails with a state conflict.
    await client.post(f"/api/v1/vms/{vm['id']}/actions/stop", headers=tenant["headers"])
    await drain_queue()
    second = await client.post(
        f"/api/v1/vms/{vm['id']}/actions/stop", headers=tenant["headers"]
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


async def test_resize_requires_stopped_state_and_adjusts_quota(client, vm_payload):
    node_id = await create_node()
    tenant = await register_tenant(client)
    vm = (
        await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    ).json()["virtual_machines"][0]
    await drain_queue()

    running_resize = await client.patch(
        f"/api/v1/vms/{vm['id']}", headers=tenant["headers"], json={"vcpu": 4}
    )
    assert running_resize.status_code == 409

    await client.post(f"/api/v1/vms/{vm['id']}/actions/stop", headers=tenant["headers"])
    await drain_queue()
    resized = await client.patch(
        f"/api/v1/vms/{vm['id']}", headers=tenant["headers"], json={"vcpu": 4}
    )
    assert resized.status_code == 200, resized.text
    assert resized.json()["vcpu"] == 4

    quota = await get_quota(tenant)
    assert quota.used_vcpu == 4
    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        assert node.reserved_vcpu == 4


def test_state_machine_edges():
    assert lifecycle.can_transition(VMStatus.QUEUED, VMStatus.PROVISIONING)
    assert lifecycle.can_transition(VMStatus.RUNNING, VMStatus.STOPPING)
    assert not lifecycle.can_transition(VMStatus.DELETED, VMStatus.RUNNING)
    assert not lifecycle.can_transition(VMStatus.STOPPED, VMStatus.PROVISIONING)
    assert not lifecycle.can_transition(VMStatus.RUNNING, VMStatus.QUEUED)


async def test_transition_helper_rejects_illegal_edges():
    vm = VirtualMachine(
        organization_id=1,
        name="x",
        hostname="x",
        status=VMStatus.DELETED,
        vcpu=1,
        memory_mb=512,
        disk_gb=10,
        image="ubuntu-24.04",
        region="eu-central",
        availability_zone="az-1",
    )
    async with AsyncSessionLocal() as session:
        with pytest.raises(LifecycleError):
            lifecycle.transition(session, vm, VMStatus.RUNNING, reason="illegal")
        assert vm.status == VMStatus.DELETED


async def test_job_attempts_are_recorded(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    job_id = (
        await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    ).json()["jobs"][0]
    await drain_queue()

    response = await client.get(f"/api/v1/jobs/{job_id}", headers=tenant["headers"])
    assert response.status_code == 200
    job = response.json()
    assert job["status"] == JobStatus.SUCCEEDED.value
    assert job["attempts"] == 1
    assert len(job["attempts_history"]) == 1
    assert job["attempts_history"][0]["status"] == "succeeded"


async def test_create_without_capacity_returns_conflict(client, vm_payload):
    await create_node(vcpu=2, memory_mb=4096, storage_gb=100)
    tenant = await register_tenant(client)

    payload = {**vm_payload, "vcpu": 8, "memory_mb": 8192, "disk_gb": 200}
    response = await client.post("/api/v1/vms", headers=tenant["headers"], json=payload)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "capacity_exhausted"

    # The failed request must not have left a quota reservation behind.
    quota = await get_quota(tenant)
    assert quota.used_vms == 0
    assert quota.used_vcpu == 0
    async with AsyncSessionLocal() as session:
        jobs = list((await session.execute(select(ProvisioningJob))).scalars())
    assert jobs == []
