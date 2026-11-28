"""Reconciliation engine tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models import (
    ComputeNode,
    ReconciliationIssue,
    ResourceReservation,
    SimulatedInstance,
)
from app.models.enums import IssueKind, ReservationState
from app.services.reconciliation import run_reconciliation
from app.worker.runner import drain_queue
from tests.conftest import create_node, register_tenant


async def _running_vm(client, tenant, vm_payload) -> int:
    vm_id = (
        await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    ).json()["virtual_machines"][0]["id"]
    await drain_queue()
    return vm_id


async def test_missing_instance_is_detected(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    vm_id = await _running_vm(client, tenant, vm_payload)

    async with AsyncSessionLocal() as session:
        instance = (
            await session.execute(
                select(SimulatedInstance).where(SimulatedInstance.name == vm_payload["name"])
            )
        ).scalar_one()
        await session.delete(instance)
        await session.commit()

    async with AsyncSessionLocal() as session:
        run = await run_reconciliation(session, organization_id=tenant["organization_id"])
        issues = list(
            (
                await session.execute(
                    select(ReconciliationIssue).where(ReconciliationIssue.run_id == run.id)
                )
            ).scalars()
        )

    assert run.discrepancy_count >= 1
    assert any(issue.kind == IssueKind.MISSING_VM for issue in issues)
    assert any(issue.virtual_machine_id == vm_id for issue in issues)


async def test_unexpected_instance_is_reported_not_deleted(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    await _running_vm(client, tenant, vm_payload)

    async with AsyncSessionLocal() as session:
        session.add(
            SimulatedInstance(
                instance_ref="mock-orphan0001",
                request_key="manual",
                node_ref="node-x",
                name="orphan-vm",
                state="running",
                vcpu=1,
                memory_mb=512,
                disk_gb=10,
                image="ubuntu-24.04",
            )
        )
        await session.commit()

    # Platform-wide run (superuser view) surfaces instances no tenant owns.
    async with AsyncSessionLocal() as session:
        run = await run_reconciliation(session, organization_id=None)
        issues = list(
            (
                await session.execute(
                    select(ReconciliationIssue).where(ReconciliationIssue.run_id == run.id)
                )
            ).scalars()
        )
        leftover = (
            await session.execute(
                select(SimulatedInstance).where(SimulatedInstance.instance_ref == "mock-orphan0001")
            )
        ).scalar_one_or_none()

    assert any(issue.kind == IssueKind.UNEXPECTED_VM for issue in issues)
    assert leftover is not None  # never deleted automatically


async def test_stale_reservation_is_released(client, vm_payload):
    node_id = await create_node()
    tenant = await register_tenant(client)
    await _running_vm(client, tenant, vm_payload)

    async with AsyncSessionLocal() as session:
        session.add(
            ResourceReservation(
                organization_id=tenant["organization_id"],
                virtual_machine_id=None,
                node_id=node_id,
                vcpu=1,
                memory_mb=512,
                disk_gb=10,
                state=ReservationState.HELD,
                expires_at=datetime.now(UTC) - timedelta(minutes=30),
            )
        )
        await session.execute(
            ComputeNode.__table__.update()
            .where(ComputeNode.id == node_id)
            .values(reserved_vcpu=ComputeNode.reserved_vcpu + 1)
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        run = await run_reconciliation(
            session, organization_id=tenant["organization_id"], dry_run=False
        )
        reservation = (
            await session.execute(
                select(ResourceReservation).where(
                    ResourceReservation.state == ReservationState.EXPIRED
                )
            )
        ).scalar_one_or_none()

    assert run.autohealed_count >= 1
    assert reservation is not None


async def test_dry_run_does_not_mutate_state(client, vm_payload):
    node_id = await create_node()
    tenant = await register_tenant(client)
    await _running_vm(client, tenant, vm_payload)

    async with AsyncSessionLocal() as session:
        session.add(
            ResourceReservation(
                organization_id=tenant["organization_id"],
                virtual_machine_id=None,
                node_id=node_id,
                vcpu=1,
                memory_mb=512,
                disk_gb=10,
                state=ReservationState.HELD,
                expires_at=datetime.now(UTC) - timedelta(minutes=5),
            )
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        await run_reconciliation(
            session, organization_id=tenant["organization_id"], dry_run=True
        )
        still_held = (
            await session.execute(
                select(ResourceReservation).where(
                    ResourceReservation.state == ReservationState.HELD,
                    ResourceReservation.virtual_machine_id.is_(None),
                )
            )
        ).scalar_one_or_none()

    assert still_held is not None


async def test_reconciliation_api(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    await _running_vm(client, tenant, vm_payload)

    response = await client.post(
        "/api/v1/reconciliation/run", headers=tenant["headers"], json={"dry_run": False}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["resources_checked"] >= 1

    runs = await client.get("/api/v1/reconciliation/runs", headers=tenant["headers"])
    assert runs.status_code == 200
    assert runs.json()["meta"]["total"] >= 1

    issues = await client.get("/api/v1/reconciliation/issues", headers=tenant["headers"])
    assert issues.status_code == 200
