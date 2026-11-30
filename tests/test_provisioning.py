"""Provisioning worker: success, retries, failure handling, idempotency."""

from __future__ import annotations

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal
from app.models import (
    ComputeNode,
    JobAttempt,
    ProvisioningJob,
    ResourceReservation,
    SimulatedInstance,
    VirtualMachine,
)
from app.models.enums import JobStatus, ReservationState, VMStatus
from app.providers import InstanceSpec, ProviderAuthError, build_provider
from app.providers.mock import MockInfrastructureProvider
from app.services.provisioning import process_job
from app.worker.runner import drain_queue
from tests.conftest import create_node, get_quota, register_tenant


async def _create_vm(client, tenant, payload) -> tuple[int, int]:
    response = await client.post("/api/v1/vms", headers=tenant["headers"], json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    return body["virtual_machines"][0]["id"], body["jobs"][0]


async def _job(job_id: int) -> ProvisioningJob:
    async with AsyncSessionLocal() as session:
        return (
            await session.execute(select(ProvisioningJob).where(ProvisioningJob.id == job_id))
        ).scalar_one()


async def _vm(vm_id: int) -> VirtualMachine:
    async with AsyncSessionLocal() as session:
        return (
            await session.execute(select(VirtualMachine).where(VirtualMachine.id == vm_id))
        ).scalar_one()


async def test_provisioning_success_creates_provider_instance(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    vm_id, job_id = await _create_vm(client, tenant, vm_payload)
    await drain_queue()

    vm = await _vm(vm_id)
    assert vm.status == VMStatus.RUNNING
    assert vm.provider_instance_id

    async with AsyncSessionLocal() as session:
        instances = list((await session.execute(select(SimulatedInstance))).scalars())
    assert len(instances) == 1
    assert instances[0].instance_ref == vm.provider_instance_id
    assert instances[0].state == "running"

    job = await _job(job_id)
    assert job.status == JobStatus.SUCCEEDED
    assert job.attempts == 1


async def test_worker_retries_transient_failures(client, vm_payload, monkeypatch):
    await create_node()
    tenant = await register_tenant(client)
    vm_id, job_id = await _create_vm(client, tenant, vm_payload)

    original = MockInfrastructureProvider.create_instance
    calls = {"count": 0}

    async def flaky(self, spec, request_key):  # noqa: ANN001
        calls["count"] += 1
        if calls["count"] <= 2:
            raise RuntimeError("simulated worker crash before provider ACK")
        return await original(self, spec, request_key)

    monkeypatch.setattr(MockInfrastructureProvider, "create_instance", flaky)
    await drain_queue()

    job = await _job(job_id)
    vm = await _vm(vm_id)
    assert job.status == JobStatus.SUCCEEDED
    assert job.attempts == 3
    assert vm.status == VMStatus.RUNNING

    async with AsyncSessionLocal() as session:
        attempts = list(
            (
                await session.execute(
                    select(JobAttempt)
                    .where(JobAttempt.job_id == job_id)
                    .order_by(JobAttempt.attempt_no)
                )
            ).scalars()
        )
        instances = (
            await session.execute(select(func.count()).select_from(SimulatedInstance))
        ).scalar_one()
    assert [attempt.status.value for attempt in attempts] == ["failed", "failed", "succeeded"]
    assert instances == 1


async def test_non_retryable_failure_releases_resources(client, vm_payload, monkeypatch):
    node_id = await create_node()
    tenant = await register_tenant(client)
    vm_id, job_id = await _create_vm(client, tenant, vm_payload)

    async def unauthorized(self, spec, request_key):  # noqa: ANN001
        raise ProviderAuthError("bad token", retryable=False)

    monkeypatch.setattr(MockInfrastructureProvider, "create_instance", unauthorized)
    await drain_queue()

    job = await _job(job_id)
    vm = await _vm(vm_id)
    assert job.status == JobStatus.FAILED
    assert job.attempts == 1
    assert vm.status == VMStatus.FAILED
    assert "bad token" in (vm.error_message or "")

    quota = await get_quota(tenant)
    assert quota.used_vms == 0
    assert quota.used_vcpu == 0
    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        reservation = (
            await session.execute(
                select(ResourceReservation).where(ResourceReservation.virtual_machine_id == vm_id)
            )
        ).scalar_one()
    assert node.reserved_vcpu == 0
    assert reservation.state == ReservationState.RELEASED


async def test_duplicate_job_delivery_is_harmless(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    vm_id, job_id = await _create_vm(client, tenant, vm_payload)
    await drain_queue()

    # Broker redelivery of an already-succeeded job must not execute again.
    assert await process_job(job_id) is False

    async with AsyncSessionLocal() as session:
        instances = (
            await session.execute(select(func.count()).select_from(SimulatedInstance))
        ).scalar_one()
        attempts = (
            await session.execute(
                select(func.count()).select_from(JobAttempt).where(JobAttempt.job_id == job_id)
            )
        ).scalar_one()
    assert instances == 1
    assert attempts == 1


async def test_provider_create_is_idempotent_per_request_key(client):
    spec = InstanceSpec(
        name="idempotent-vm",
        vcpu=2,
        memory_mb=2048,
        disk_gb=40,
        image="ubuntu-24.04",
        node_ref="mock-node",
        region="eu-central",
        availability_zone="az-1",
    )
    provider = build_provider("mock")
    first = await provider.create_instance(spec, request_key="vm:999:create")
    second = await provider.create_instance(spec, request_key="vm:999:create")
    assert first.instance_id == second.instance_id

    await provider.stop_instance(first.instance_id)
    info = await provider.get_instance(first.instance_id)
    assert info is not None and info.state == "stopped"
    await provider.delete_instance(first.instance_id)
    assert await provider.get_instance(first.instance_id) is None


async def test_failed_stop_does_not_destroy_running_vm(client, vm_payload, monkeypatch):
    await create_node()
    tenant = await register_tenant(client)
    vm_id, _ = await _create_vm(client, tenant, vm_payload)
    await drain_queue()

    stop_response = await client.post(
        f"/api/v1/vms/{vm_id}/actions/stop", headers=tenant["headers"]
    )
    job_id = stop_response.json()["job_id"]

    async def failing_stop(self, instance_id):  # noqa: ANN001
        raise ProviderAuthError("cannot stop", retryable=False)

    monkeypatch.setattr(MockInfrastructureProvider, "stop_instance", failing_stop)
    await drain_queue()

    vm = await _vm(vm_id)
    assert vm.status == VMStatus.RUNNING
    assert (await _job(job_id)).status == JobStatus.FAILED
    quota = await get_quota(tenant)
    assert quota.used_vms == 1


async def test_cancel_queued_job(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    vm_id, job_id = await _create_vm(client, tenant, vm_payload)

    response = await client.post(f"/api/v1/jobs/{job_id}/cancel", headers=tenant["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    quota = await get_quota(tenant)
    assert quota.used_vms == 0
    vm = await _vm(vm_id)
    assert vm.status == VMStatus.FAILED
