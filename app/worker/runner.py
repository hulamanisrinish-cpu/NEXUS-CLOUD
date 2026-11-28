"""Inline worker used by development deployments and the test-suite.

In production ``PROVISIONING_MODE=celery`` dispatches the same
``process_job`` coroutine from Celery workers. Keeping one implementation
means the API and the worker cannot drift apart.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.models import OutboxEvent
from app.models.enums import OutboxStatus
from app.services import provisioning

logger = get_logger("nexus.worker")


async def publish_outbox(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    limit: int = 100,
) -> int:
    """Deliver pending outbox events.

    With ``PROVISIONING_MODE=celery`` events are handed to the broker; in
    inline mode they are acknowledged immediately after being recorded. The
    outbox row remains the audit trail either way.
    """
    async with session_factory() as session:
        events = list(
            (
                await session.execute(
                    select(OutboxEvent)
                    .where(OutboxEvent.status == OutboxStatus.PENDING)
                    .order_by(OutboxEvent.id)
                    .limit(limit)
                )
            ).scalars()
        )
        for event in events:
            try:
                if settings.PROVISIONING_MODE == "celery":
                    from app.worker.celery_app import celery_app

                    celery_app.send_task(
                        "nexus.dispatch_event", args=[event.topic, event.payload], retry=False
                    )
                event.status = OutboxStatus.PUBLISHED
                event.published_at = datetime.now(UTC)
            except Exception as exc:  # noqa: BLE001
                event.attempts += 1
                event.last_error = f"{type(exc).__name__}: {exc}"[:500]
                if event.attempts >= 10:
                    event.status = OutboxStatus.FAILED
                logger.warning("outbox_publish_failed", event_id=event.id, error=event.last_error)
        await session.commit()
        return len(events)


class Worker:
    def __init__(
        self,
        *,
        stop_event: asyncio.Event | None = None,
        session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
        worker_id: str | None = None,
    ) -> None:
        self.stop_event = stop_event or asyncio.Event()
        self.session_factory = session_factory
        self.worker_id = worker_id or settings.WORKER_ID

    async def run_once(self, max_jobs: int = 20) -> int:
        processed = 0
        while processed < max_jobs and not self.stop_event.is_set():
            async with self.session_factory() as session:
                job_id = await provisioning.next_queued_job(session)
            if job_id is None:
                break
            executed = await provisioning.process_job(
                job_id, session_factory=self.session_factory, worker_id=self.worker_id
            )
            if not executed:
                break
            processed += 1
        await publish_outbox(self.session_factory)
        return processed

    async def run_forever(self) -> None:
        logger.info("worker_started", worker_id=self.worker_id, mode=settings.PROVISIONING_MODE)
        while not self.stop_event.is_set():
            try:
                processed = await self.run_once()
            except asyncio.CancelledError:  # pragma: no cover - shutdown path
                raise
            except Exception:  # noqa: BLE001
                logger.exception("worker_tick_failed")
                processed = 0
            if processed == 0:
                try:
                    await asyncio.wait_for(
                        self.stop_event.wait(), timeout=settings.WORKER_POLL_INTERVAL_SECONDS
                    )
                except TimeoutError:
                    pass
        logger.info("worker_stopped", worker_id=self.worker_id)


async def drain_queue(max_jobs: int = 100) -> int:
    """Test/demo helper: process queued jobs until the queue is empty."""
    worker = Worker(stop_event=asyncio.Event(), worker_id="drain")
    return await worker.run_once(max_jobs=max_jobs)
