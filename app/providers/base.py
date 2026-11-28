"""Provider-independent infrastructure interface.

Business logic talks only to this interface. The mock provider is used for
deterministic development, tests and CI; the Proxmox provider performs real
HTTP calls against a Proxmox VE cluster when credentials are configured.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class InfrastructureError(Exception):
    """Base provider error. ``retryable`` drives job retry decisions."""

    retryable = True

    def __init__(self, message: str, *, retryable: bool | None = None) -> None:
        super().__init__(message)
        self.message = message
        if retryable is not None:
            self.retryable = retryable


class ProviderTimeout(InfrastructureError):
    retryable = True


class ProviderAuthError(InfrastructureError):
    retryable = False


class ProviderNotFound(InfrastructureError):
    retryable = False


class ProviderConflict(InfrastructureError):
    retryable = False


@dataclass(slots=True)
class InstanceSpec:
    name: str
    vcpu: int
    memory_mb: int
    disk_gb: int
    image: str
    node_ref: str
    region: str
    availability_zone: str
    ssh_public_key: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)


@dataclass(slots=True)
class InstanceInfo:
    instance_id: str
    name: str
    state: str
    node_ref: str
    vcpu: int
    memory_mb: int
    disk_gb: int
    image: str
    ip_address: str | None = None


@dataclass(slots=True)
class NodeCapacity:
    node_ref: str
    total_vcpu: int
    total_memory_mb: int
    total_storage_gb: int
    used_vcpu: int = 0
    used_memory_mb: int = 0
    used_storage_gb: int = 0
    healthy: bool = True


class InfrastructureProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def create_instance(self, spec: InstanceSpec, request_key: str) -> InstanceInfo:
        """Create an instance. Must be idempotent for a given ``request_key``."""

    @abstractmethod
    async def start_instance(self, instance_id: str) -> InstanceInfo: ...

    @abstractmethod
    async def stop_instance(self, instance_id: str) -> InstanceInfo: ...

    @abstractmethod
    async def restart_instance(self, instance_id: str) -> InstanceInfo: ...

    @abstractmethod
    async def delete_instance(self, instance_id: str) -> None: ...

    @abstractmethod
    async def get_instance(self, instance_id: str) -> InstanceInfo | None: ...

    @abstractmethod
    async def list_instances(self) -> list[InstanceInfo]: ...

    @abstractmethod
    async def get_node_capacity(self, node_ref: str) -> NodeCapacity: ...

    @abstractmethod
    async def health(self) -> bool: ...

    async def close(self) -> None:
        return None

    @staticmethod
    async def check_timeout(awaitable, seconds: float):  # noqa: ANN001, ANN205
        import asyncio

        try:
            return await asyncio.wait_for(awaitable, timeout=seconds)
        except TimeoutError as exc:
            raise ProviderTimeout("Infrastructure provider timed out") from exc
