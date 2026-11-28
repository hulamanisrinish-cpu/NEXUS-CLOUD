"""Provider factory."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.providers.base import (
    InfrastructureError,
    InfrastructureProvider,
    InstanceInfo,
    InstanceSpec,
    NodeCapacity,
    ProviderAuthError,
    ProviderConflict,
    ProviderNotFound,
    ProviderTimeout,
)
from app.providers.mock import MockInfrastructureProvider
from app.providers.proxmox import ProxmoxProvider

__all__ = [
    "InfrastructureError",
    "InfrastructureProvider",
    "InstanceInfo",
    "InstanceSpec",
    "MockInfrastructureProvider",
    "NodeCapacity",
    "ProviderAuthError",
    "ProviderConflict",
    "ProviderNotFound",
    "ProviderTimeout",
    "ProxmoxProvider",
    "build_provider",
]


def build_provider(
    name: str | None = None,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> InfrastructureProvider:
    provider_name = (name or settings.PROVIDER).lower()
    if provider_name == "mock":
        if session_factory is None:
            from app.core.database import AsyncSessionLocal

            session_factory = AsyncSessionLocal
        return MockInfrastructureProvider(session_factory)
    if provider_name == "proxmox":
        return ProxmoxProvider(
            base_url=settings.PROXMOX_API_URL,
            token_id=settings.PROXMOX_TOKEN_ID,
            token_secret=settings.PROXMOX_TOKEN_SECRET,
            verify_tls=settings.PROXMOX_VERIFY_TLS,
            timeout=settings.PROVIDER_TIMEOUT_SECONDS,
            default_node=settings.PROXMOX_NODE,
        )
    raise ValueError(f"Unknown provider: {provider_name}")
