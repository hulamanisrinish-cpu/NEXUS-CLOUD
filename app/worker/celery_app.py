"""Celery application and tasks.

At-least-once delivery is assumed throughout: task retries and broker
redelivery are possible, so every task is idempotent by construction.
"""

from __future__ import annotations

import asyncio
from datetime import UTC

from celery import Celery
from celery.schedules import schedule

from app.core.config import settings

celery_app = Celery(
    "nexus",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    task_time_limit=settings.PROVISIONING_JOB_TIMEOUT_SECONDS + 60,
    task_soft_time_limit=settings.PROVISIONING_JOB_TIMEOUT_SECONDS + 30,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    timezone="UTC",
    beat_schedule={
        "enqueue-due-provisioning-jobs": {
            "task": "nexus.enqueue_due_jobs",
            "schedule": schedule(run_every=10),
        },
        "publish-outbox": {
            "task": "nexus.publish_outbox",
            "schedule": schedule(run_every=10),
        },
        "worker-heartbeat": {
            "task": "nexus.worker_heartbeat",
            "schedule": schedule(run_every=30),
        },
    },
)


@celery_app.task(name="nexus.process_provisioning_job", bind=True, max_retries=0)
def process_provisioning_job(self, job_id: int) -> bool:  # noqa: ANN001
    from app.services.provisioning import process_job

    return asyncio.run(process_job(job_id))


@celery_app.task(name="nexus.enqueue_due_jobs")
def enqueue_due_jobs() -> int:
    """Translate durable DB queue state into broker messages.

    The database is the source of truth; the broker only carries wake-ups, so
    a broker outage delays work rather than losing it.
    """
    from sqlalchemy import select

    from app.core.database import AsyncSessionLocal
    from app.models import ProvisioningJob
    from app.models.enums import JobStatus

    async def _run() -> int:
        async with AsyncSessionLocal() as session:
            job_ids = list(
                (
                    await session.execute(
                        select(ProvisioningJob.id).where(ProvisioningJob.status == JobStatus.QUEUED)
                    )
                )
                .scalars()
                .all()
            )
        for job_id in job_ids:
            process_provisioning_job.delay(job_id)
        return len(job_ids)

    return asyncio.run(_run())


@celery_app.task(name="nexus.publish_outbox")
def publish_outbox_task() -> int:
    from app.worker.runner import publish_outbox

    return asyncio.run(publish_outbox())


@celery_app.task(name="nexus.dispatch_event")
def dispatch_event(topic: str, payload: dict) -> dict:
    """Placeholder consumer for outbox events (notifications/websockets).

    Events are acknowledged and logged; no external side effects are claimed.
    """
    return {"topic": topic, "payload": payload, "delivered": True}


@celery_app.task(name="nexus.worker_heartbeat")
def worker_heartbeat() -> dict:
    import os
    import socket
    from datetime import datetime

    return {
        "worker": socket.gethostname(),
        "pid": os.getpid(),
        "at": datetime.now(UTC).isoformat(),
    }
