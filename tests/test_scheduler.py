"""Scheduler strategy and constraint tests."""

from __future__ import annotations

import pytest
from sqlalchemy import select, update

from app.core.database import AsyncSessionLocal
from app.core.errors import CapacityExhausted
from app.models import ComputeNode, VirtualMachine
from app.services import scheduler
from app.services.scheduler import PlacementRequest
from tests.conftest import create_node, register_tenant


async def _prepare_nodes():
    a = await create_node(name="node-a", vcpu=4, memory_mb=4096, storage_gb=100)
    b = await create_node(name="node-b", vcpu=8, memory_mb=16384, storage_gb=400)
    c = await create_node(name="node-c", vcpu=8, memory_mb=16384, storage_gb=400)
    async with AsyncSessionLocal() as session:
        # node-a: 75% full, node-b: empty, node-c: 50% full
        await session.execute(
            update(ComputeNode)
            .where(ComputeNode.id == a)
            .values(reserved_vcpu=3, reserved_memory_mb=3072, reserved_storage_gb=75)
        )
        await session.execute(
            update(ComputeNode)
            .where(ComputeNode.id == c)
            .values(reserved_vcpu=4, reserved_memory_mb=8192, reserved_storage_gb=200)
        )
        await session.commit()
    return a, b, c


def _request(**overrides) -> PlacementRequest:
    values = {
        "vcpu": 1,
        "memory_mb": 1024,
        "disk_gb": 10,
        "region": "eu-central",
        "availability_zone": None,
    }
    values.update(overrides)
    return PlacementRequest(**values)


async def test_strategies_pick_different_nodes(client):
    a, b, _c = await _prepare_nodes()
    async with AsyncSessionLocal() as session:
        first_fit = await scheduler.evaluate(session, _request(strategy="first_fit"))
        best_fit = await scheduler.evaluate(session, _request(strategy="best_fit"))
        spread = await scheduler.evaluate(session, _request(strategy="spread"))
        aware = await scheduler.evaluate(session, _request(strategy="resource_aware"))

    assert first_fit.selected.id == a
    assert best_fit.selected.id == a
    assert spread.selected.id == b
    assert aware.selected.id == b
    assert all(decision.feasible == 3 for decision in (first_fit, best_fit, spread, aware))


async def test_region_and_availability_zone_constraints(client):
    await create_node(name="eu-az1", region="eu-central", availability_zone="az-1")
    await create_node(name="eu-az2", region="eu-central", availability_zone="az-2")
    us = await create_node(name="us-az1", region="us-east", availability_zone="az-1")

    async with AsyncSessionLocal() as session:
        decision = await scheduler.evaluate(
            session, _request(region="us-east", availability_zone="az-1")
        )
    assert decision.selected.id == us


async def test_unhealthy_nodes_are_excluded(client):
    from app.models.enums import NodeStatus

    healthy = await create_node(name="healthy")
    await create_node(name="draining", status=NodeStatus.MAINTENANCE)

    async with AsyncSessionLocal() as session:
        decision = await scheduler.evaluate(session, _request())
    assert decision.selected.id == healthy


async def test_no_capacity_raises(client):
    await create_node(vcpu=2, memory_mb=2048, storage_gb=50)
    async with AsyncSessionLocal() as session:
        with pytest.raises(CapacityExhausted):
            await scheduler.place_and_reserve(session, _request(vcpu=8))
        decision = await scheduler.evaluate(session, _request(vcpu=8))
    assert decision.selected is None
    assert decision.feasible == 0


async def test_anti_affinity_excludes_nodes_with_matching_tags(client):
    tenant = await register_tenant(client)
    a = await create_node(name="affinity-a")
    b = await create_node(name="affinity-b")

    async with AsyncSessionLocal() as session:
        session.add(
            VirtualMachine(
                organization_id=tenant["organization_id"],
                name="existing-web",
                hostname="existing-web",
                vcpu=1,
                memory_mb=512,
                disk_gb=10,
                image="ubuntu-24.04",
                region="eu-central",
                availability_zone="az-1",
                node_id=a,
                tags=["web"],
            )
        )
        await session.commit()

        decision = await scheduler.evaluate(session, _request(anti_affinity_tags=["web"]))
    assert decision.selected.id == b
    blocked = [c for c in decision.candidates if c.node.id == a][0]
    assert "anti-affinity" in (blocked.reason or "")


async def test_comparison_returns_all_strategies(client):
    await _prepare_nodes()
    async with AsyncSessionLocal() as session:
        decisions = await scheduler.compare_strategies(session, _request())
    assert [decision.strategy for decision in decisions] == list(scheduler.STRATEGIES)
    assert all(decision.latency_ms >= 0 for decision in decisions)


async def test_reserve_and_release_capacity(client):
    node_id = await create_node(vcpu=4, memory_mb=4096, storage_gb=100)
    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        assert await scheduler.reserve_capacity(session, node, _request(vcpu=2))
        await session.commit()
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        assert node.reserved_vcpu == 2
        await scheduler.release_capacity(session, node_id, _request(vcpu=2))
        await session.commit()
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
    assert node.reserved_vcpu == 0


async def test_oversubscription_is_disabled_by_default(client):
    node_id = await create_node(vcpu=2, memory_mb=2048, storage_gb=50)
    async with AsyncSessionLocal() as session:
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        assert await scheduler.reserve_capacity(
            session, node, _request(vcpu=2, memory_mb=2048, disk_gb=50)
        )
        await session.commit()
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == node_id))
        ).scalar_one()
        # No room for a second equal request without an explicit factor > 1.
        assert not await scheduler.reserve_capacity(
            session, node, _request(vcpu=1, memory_mb=256, disk_gb=1)
        )
