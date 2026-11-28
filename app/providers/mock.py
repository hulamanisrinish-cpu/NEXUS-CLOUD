"""Deterministic mock infrastructure provider.

Observed state lives in the ``simulated_instances`` table — deliberately a
separate store from the control-plane's own ``virtual_machines`` table, so the
reconciliation engine has a genuine external-world view to compare against.
This is simulated infrastructure and is labelled as such in the API, docs and
dashboard.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.metrics import PROVIDER_LATENCY, PROVIDER_REQUESTS
from app.models import SimulatedInstance
from app.providers.base import (
    InfrastructureProvider,
    InstanceInfo,
    InstanceSpec,
    NodeCapacity,
    ProviderNotFound,
)

STATE_RUNNING = "running"
STATE_STOPPED = "stopped"
STATE_DELETED = "deleted"


def _to_info(row: SimulatedInstance) -> InstanceInfo:
    return InstanceInfo(
        instance_id=row.instance_ref,
        name=row.name,
        state=row.state,
        node_ref=row.node_ref,
        vcpu=row.vcpu,
        memory_mb=row.memory_mb,
        disk_gb=row.disk_gb,
        image=row.image,
        ip_address=row.ip_address,
    )


class MockInfrastructureProvider(InfrastructureProvider):
    name = "mock"

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def _observe(self, operation: str, coro):  # noqa: ANN001, ANN201
        started = asyncio.get_event_loop().time()
        outcome = "success"
        try:
            if settings.MOCK_PROVIDER_LATENCY_MS:
                await asyncio.sleep(settings.MOCK_PROVIDER_LATENCY_MS / 1000)
            return await coro
        except Exception:
            outcome = "error"
            raise
        finally:
            PROVIDER_REQUESTS.labels(
                provider=self.name, operation=operation, outcome=outcome
            ).inc()
            PROVIDER_LATENCY.labels(provider=self.name, operation=operation).observe(
                asyncio.get_event_loop().time() - started
            )

    def _should_fail(self, request_key: str) -> bool:
        if settings.MOCK_PROVIDER_FAIL_RATE <= 0:
            return False
        digest = int(hashlib.sha256(request_key.encode()).hexdigest()[:8], 16)
        return (digest % 1000) / 1000 < settings.MOCK_PROVIDER_FAIL_RATE

    async def create_instance(self, spec: InstanceSpec, request_key: str) -> InstanceInfo:
        async def _create() -> InstanceInfo:
            async with self._session_factory() as session:
                existing = (
                    await session.execute(
                        select(SimulatedInstance).where(
                            SimulatedInstance.request_key == request_key
                        )
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    return _to_info(existing)
                if self._should_fail(request_key):
                    raise RuntimeError("Simulated provider failure")

                instance_ref = f"mock-{uuid.uuid4().hex[:12]}"
                # Deterministic, non-routable documentation range (RFC 5737).
                octet = int(instance_ref[-2:], 16)
                row = SimulatedInstance(
                    instance_ref=instance_ref,
                    request_key=request_key,
                    node_ref=spec.node_ref,
                    name=spec.name,
                    state=STATE_RUNNING,
                    vcpu=spec.vcpu,
                    memory_mb=spec.memory_mb,
                    disk_gb=spec.disk_gb,
                    image=spec.image,
                    ip_address=f"203.0.113.{(octet % 253) + 1}",
                )
                session.add(row)
                await session.commit()
                return _to_info(row)

        return await self._observe("create_instance", _create())

    async def _get(self, instance_id: str) -> SimulatedInstance:
        async with self._session_factory() as session:
            row = (
                await session.execute(
                    select(SimulatedInstance).where(SimulatedInstance.instance_ref == instance_id)
                )
            ).scalar_one_or_none()
            if row is None or row.state == STATE_DELETED:
                raise ProviderNotFound(f"Instance {instance_id} not found")
            return row

    async def _set_state(self, instance_id: str, state: str) -> InstanceInfo:
        async with self._session_factory() as session:
            row = (
                await session.execute(
                    select(SimulatedInstance).where(SimulatedInstance.instance_ref == instance_id)
                )
            ).scalar_one_or_none()
            if row is None:
                raise ProviderNotFound(f"Instance {instance_id} not found")
            row.state = state
            row.updated_at = datetime.now(UTC)
            await session.commit()
            return _to_info(row)

    async def start_instance(self, instance_id: str) -> InstanceInfo:
        return await self._observe("start_instance", self._set_state(instance_id, STATE_RUNNING))

    async def stop_instance(self, instance_id: str) -> InstanceInfo:
        return await self._observe("stop_instance", self._set_state(instance_id, STATE_STOPPED))

    async def restart_instance(self, instance_id: str) -> InstanceInfo:
        return await self._observe("restart_instance", self._set_state(instance_id, STATE_RUNNING))

    async def delete_instance(self, instance_id: str) -> None:
        async with self._session_factory() as session:
            row = (
                await session.execute(
                    select(SimulatedInstance).where(SimulatedInstance.instance_ref == instance_id)
                )
            ).scalar_one_or_none()
            if row is not None:
                row.state = STATE_DELETED
                await session.commit()

    async def get_instance(self, instance_id: str) -> InstanceInfo | None:
        async with self._session_factory() as session:
            row = (
                await session.execute(
                    select(SimulatedInstance).where(SimulatedInstance.instance_ref == instance_id)
                )
            ).scalar_one_or_none()
            if row is None or row.state == STATE_DELETED:
                return None
            return _to_info(row)

    async def list_instances(self) -> list[InstanceInfo]:
        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(SimulatedInstance).where(SimulatedInstance.state != STATE_DELETED)
                )
            ).scalars()
            return [_to_info(row) for row in rows]

    async def get_node_capacity(self, node_ref: str) -> NodeCapacity:
        async with self._session_factory() as session:
            rows = list(
                (
                    await session.execute(
                        select(SimulatedInstance).where(
                            SimulatedInstance.node_ref == node_ref,
                            SimulatedInstance.state != STATE_DELETED,
                        )
                    )
                )
                .scalars()
                .all()
            )
        return NodeCapacity(
            node_ref=node_ref,
            total_vcpu=sum(row.vcpu for row in rows),
            total_memory_mb=sum(row.memory_mb for row in rows),
            total_storage_gb=sum(row.disk_gb for row in rows),
            used_vcpu=sum(row.vcpu for row in rows if row.state == STATE_RUNNING),
            used_memory_mb=sum(row.memory_mb for row in rows if row.state == STATE_RUNNING),
            used_storage_gb=sum(row.disk_gb for row in rows),
        )

    async def health(self) -> bool:
        return True
