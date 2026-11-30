"""Health and dependency checks exposed under the versioned API."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.config import settings
from app.core.database import get_db
from app.providers import build_provider

router = APIRouter()


@router.get("")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "nexus-cloud-api",
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "provider": settings.PROVIDER,
        "provisioning_mode": settings.PROVISIONING_MODE,
    }


@router.get("/dependencies")
async def dependencies(
    ctx: Annotated[AuthContext, Depends(require_permission("org:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    database_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        database_ok = False

    provider = build_provider()
    try:
        provider_ok = await provider.health()
    except Exception:  # noqa: BLE001
        provider_ok = False
    finally:
        await provider.close()

    return {
        "database": {"ok": database_ok},
        "provider": {
            "name": provider.name,
            "ok": provider_ok,
            "simulated": provider.name == "mock",
        },
        "provisioning_mode": settings.PROVISIONING_MODE,
    }
