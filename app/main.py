"""NEXUS CLOUD API application."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response as FastAPIResponse
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.core.errors import install_error_handlers
from app.core.logging import get_logger
from app.middleware.context import RequestContextMiddleware, configure_observability
from app.services.rbac import ensure_rbac_seeded
from app.worker.runner import Worker

logger = get_logger("nexus.main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_observability()
    if settings.AUTO_CREATE_SCHEMA:
        from app import models as _models  # noqa: F401  (register metadata)
        from app.core.database import Base

        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        await ensure_rbac_seeded(session)
        await session.commit()

    worker_task: asyncio.Task | None = None
    stop_event = asyncio.Event()
    if settings.PROVISIONING_MODE == "inline" and not settings.is_test:
        worker = Worker(stop_event=stop_event)
        worker_task = asyncio.create_task(worker.run_forever(), name="nexus-inline-worker")

    logger.info(
        "application_started",
        environment=settings.ENVIRONMENT,
        provider=settings.PROVIDER,
        provisioning_mode=settings.PROVISIONING_MODE,
    )
    try:
        yield
    finally:
        stop_event.set()
        if worker_task is not None:
            worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker_task
        await engine.dispose()
        logger.info("application_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description=settings.DESCRIPTION,
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Organization-Id",
            "X-API-Key",
            "Idempotency-Key",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    app.include_router(api_router, prefix=settings.API_V1_STR)

    @app.get("/health", tags=["health"], include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "nexus-cloud-api", "version": settings.VERSION}

    @app.get("/metrics", include_in_schema=False)
    async def metrics(request: Request) -> FastAPIResponse:
        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

        if settings.METRICS_TOKEN:
            provided = request.headers.get("authorization", "")
            if provided != f"Bearer {settings.METRICS_TOKEN}":
                return FastAPIResponse(status_code=401, content=b"unauthorized")
        return FastAPIResponse(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/ready", tags=["health"])
    async def ready() -> dict[str, object]:
        checks: dict[str, object] = {
            "database": False,
            "redis": None,
            "provider": settings.PROVIDER,
        }
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            checks["database"] = True
        except Exception as exc:  # noqa: BLE001
            checks["database_error"] = type(exc).__name__
        if settings.REDIS_URL:
            from redis.asyncio import Redis

            client = Redis.from_url(settings.REDIS_URL)
            try:
                checks["redis"] = bool(await client.ping())
            except Exception:  # noqa: BLE001
                checks["redis"] = False
            finally:
                await client.aclose()  # type: ignore[attr-defined]
        status = "ready" if checks["database"] and checks["redis"] is not False else "degraded"
        return {"status": status, "checks": checks}

    return app


app = create_app()
