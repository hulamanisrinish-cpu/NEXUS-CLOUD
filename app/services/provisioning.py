"""Provisioning engine: quota reservation, placement, jobs and worker execution.

Guarantees
----------
* Creation is transactional: quota, node capacity, VM row, job and outbox event
  commit together or not at all.
* Jobs are claimed with a conditional ``UPDATE`` (``WHERE status='queued'``), so
  duplicate deliveries are harmless.
* Provider calls use a stable ``request_key`` (``vm:<id>:create``), so a retried
  job cannot create a second instance.
* Delivery is at-least-once. There is no exactly-once claim anywhere.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.db import rowcount
from app.core.errors import Conflict, NotFound
from app.core.logging import get_logger
from app.core.metrics import (
    JOB_COUNT,
    JOB_DURATION,
    JOB_FAILURES,
    JOB_RETRIES,
    QUEUE_DEPTH,
    RESERVATION_GAUGE,
)
from app.models import (
    ComputeNode,
    IdempotencyRecord,
    JobAttempt,
    LifecycleTransition,
    OutboxEvent,
    ProvisioningJob,
    ResourceReservation,
    VirtualMachine,
)
from app.models.enums import (
    AuditOutcome,
    JobStatus,
    JobType,
    OutboxStatus,
    ReservationState,
    VMStatus,
)
from app.providers import InfrastructureError, InstanceSpec, build_provider
from app.schemas.infrastructure import VMCreate, VMRead
from app.services import audit, lifecycle, scheduler
from app.services import quota as quota_service
from app.services.quota import QuotaRequest

logger = get_logger("nexus.provisioning")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def request_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def enqueue_job(
    session: AsyncSession,
    *,
    organization_id: int,
    vm_id: int | None,
    job_type: JobType,
    payload: dict,
    requested_by_id: int | None,
    max_attempts: int | None = None,
) -> ProvisioningJob:
    job = ProvisioningJob(
        organization_id=organization_id,
        virtual_machine_id=vm_id,
        job_type=job_type,
        status=JobStatus.QUEUED,
        max_attempts=max_attempts or settings.PROVISIONING_MAX_ATTEMPTS,
        payload=payload,
        requested_by_id=requested_by_id,
        available_at=_utcnow(),
    )
    session.add(job)
    return job


def add_outbox(session: AsyncSession, topic: str, payload: dict) -> OutboxEvent:
    event = OutboxEvent(topic=topic, payload=payload, status=OutboxStatus.PENDING)
    session.add(event)
    return event


async def _release_vm_resources(
    session: AsyncSession, vm: VirtualMachine, *, reason: str
) -> None:
    reservation = (
        await session.execute(
            select(ResourceReservation)
            .where(
                ResourceReservation.virtual_machine_id == vm.id,
                ResourceReservation.state.in_([ReservationState.HELD, ReservationState.COMMITTED]),
            )
            .order_by(ResourceReservation.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    request = QuotaRequest(
        vms=1,
        vcpu=vm.vcpu,
        memory_mb=vm.memory_mb,
        disk_gb=vm.disk_gb,
        public_ips=1 if vm.public_ip else 0,
    )
    await quota_service.release(session, vm.organization_id, request)

    if reservation is not None:
        if reservation.node_id:
            await scheduler.release_capacity(
                session,
                reservation.node_id,
                scheduler.PlacementRequest(
                    vcpu=reservation.vcpu,
                    memory_mb=reservation.memory_mb,
                    disk_gb=reservation.disk_gb,
                    region=vm.region,
                ),
            )
        reservation.state = ReservationState.RELEASED
        reservation.released_at = _utcnow()
        logger.info(
            "reservation_released",
            reservation_id=reservation.id,
            virtual_machine_id=vm.id,
            reason=reason,
        )
    RESERVATION_GAUGE.labels(state="held").set(
        int(
            (
                await session.execute(
                    select(func.count()).select_from(ResourceReservation).where(
                        ResourceReservation.state == ReservationState.HELD
                    )
                )
            ).scalar_one()
        )
    )


async def create_vms(
    session: AsyncSession,
    *,
    organization_id: int,
    actor_user_id: int | None,
    payload: VMCreate,
    idempotency_key: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> tuple[list[VirtualMachine], list[int], bool]:
    """Create ``payload.count`` VMs. Returns (vms, job_ids, idempotent_replay)."""
    body = payload.model_dump(mode="json")
    digest = request_hash(body)
    record: IdempotencyRecord | None = None

    if idempotency_key:
        if len(idempotency_key) < 8:
            raise Conflict("Idempotency-Key must be at least 8 characters")
        existing = (
            await session.execute(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.organization_id == organization_id,
                    IdempotencyRecord.endpoint == "POST:/vms",
                    IdempotencyRecord.key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return await _replay(session, existing, digest, organization_id)
        record = IdempotencyRecord(
            organization_id=organization_id,
            endpoint="POST:/vms",
            key=idempotency_key,
            request_hash=digest,
            state="in_progress",
        )
        session.add(record)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            existing = (
                await session.execute(
                    select(IdempotencyRecord).where(
                        IdempotencyRecord.organization_id == organization_id,
                        IdempotencyRecord.endpoint == "POST:/vms",
                        IdempotencyRecord.key == idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                raise Conflict("Concurrent request with the same idempotency key") from None
            return await _replay(session, existing, digest, organization_id)

    created: list[VirtualMachine] = []
    jobs: list[ProvisioningJob] = []
    try:
        aggregate = QuotaRequest(
            vms=payload.count,
            vcpu=payload.vcpu * payload.count,
            memory_mb=payload.memory_mb * payload.count,
            disk_gb=payload.disk_gb * payload.count,
            jobs=payload.count,
        )
        await quota_service.reserve(session, organization_id, aggregate)

        for index in range(payload.count):
            name = payload.name if payload.count == 1 else f"{payload.name}-{index + 1}"
            placement = scheduler.PlacementRequest(
                vcpu=payload.vcpu,
                memory_mb=payload.memory_mb,
                disk_gb=payload.disk_gb,
                region=payload.region,
                availability_zone=payload.availability_zone,
                strategy=None,
                anti_affinity_tags=payload.tags,
            )
            node, decision = await scheduler.place_and_reserve(session, placement)

            vm = VirtualMachine(
                organization_id=organization_id,
                name=name,
                hostname=payload.hostname or name,
                status=VMStatus.REQUESTED,
                vcpu=payload.vcpu,
                memory_mb=payload.memory_mb,
                disk_gb=payload.disk_gb,
                image=payload.image,
                region=payload.region,
                availability_zone=payload.availability_zone,
                ssh_public_key=payload.ssh_public_key,
                metadata_json=payload.metadata,
                tags=payload.tags,
                node_id=node.id,
                provider=settings.PROVIDER,
                created_by_id=actor_user_id,
            )
            session.add(vm)
            await session.flush()

            session.add(
                ResourceReservation(
                    organization_id=organization_id,
                    virtual_machine_id=vm.id,
                    node_id=node.id,
                    vcpu=payload.vcpu,
                    memory_mb=payload.memory_mb,
                    disk_gb=payload.disk_gb,
                    state=ReservationState.HELD,
                    expires_at=_utcnow()
                    + timedelta(minutes=settings.RESERVATION_TTL_MINUTES),
                )
            )
            session.add(
                LifecycleTransition(
                    virtual_machine_id=vm.id,
                    from_status=None,
                    to_status=VMStatus.REQUESTED,
                    reason="creation requested",
                    actor_user_id=actor_user_id,
                )
            )
            lifecycle.transition(
                session,
                vm,
                VMStatus.QUEUED,
                reason="queued for provisioning",
                actor_user_id=actor_user_id,
            )
            job = enqueue_job(
                session,
                organization_id=organization_id,
                vm_id=vm.id,
                job_type=JobType.CREATE,
                payload={"vm_id": vm.id, "name": name, "strategy": decision.strategy},
                requested_by_id=actor_user_id,
            )
            jobs.append(job)
            created.append(vm)
            audit.record(
                session,
                action="vm.create_requested",
                resource_type="virtual_machine",
                resource_id=vm.id,
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={
                    "name": name,
                    "vcpu": vm.vcpu,
                    "memory_mb": vm.memory_mb,
                    "disk_gb": vm.disk_gb,
                    "node_id": node.id,
                    "strategy": decision.strategy,
                    "idempotency_key": idempotency_key,
                },
            )

        await session.flush()
        for job in jobs:
            add_outbox(
                session,
                "provisioning.job.queued",
                {"job_id": job.id, "organization_id": organization_id, "type": job.job_type.value},
            )

        if record is not None:
            record.state = "completed"
            record.completed_at = _utcnow()
            record.response_status = 201
            record.resource_id = str(created[0].id) if created else None
            record.response_body = {
                "virtual_machines": [
                    VMRead.model_validate(vm).model_dump(mode="json") for vm in created
                ],
                "jobs": [job.id for job in jobs],
                "idempotent_replay": False,
            }

        await session.commit()
    except Exception:
        await session.rollback()
        if record is not None:
            await _discard_idempotency(organization_id, idempotency_key)
        raise

    await _refresh_queue_depth(session)
    return created, [job.id for job in jobs], False


async def _discard_idempotency(organization_id: int, key: str | None) -> None:
    if not key:
        return
    try:
        async with AsyncSessionLocal() as cleanup:
            await cleanup.execute(
                delete(IdempotencyRecord).where(
                    IdempotencyRecord.organization_id == organization_id,
                    IdempotencyRecord.key == key,
                )
            )
            await cleanup.commit()
    except Exception:  # pragma: no cover - best effort cleanup
        logger.warning("idempotency_cleanup_failed", key=key)


async def _replay(
    session: AsyncSession,
    record: IdempotencyRecord,
    digest: str,
    organization_id: int,
) -> tuple[list[VirtualMachine], list[int], bool]:
    if record.request_hash != digest:
        raise Conflict(
            "This Idempotency-Key was already used with a different request body"
        )
    if record.state != "completed" or not record.response_body:
        raise Conflict("A request with this Idempotency-Key is still in progress")
    data = record.response_body
    ids = [vm["id"] for vm in data.get("virtual_machines", [])]
    vms = []
    if ids:
        vms = list(
            (
                await session.execute(
                    select(VirtualMachine).where(
                        VirtualMachine.organization_id == organization_id,
                        VirtualMachine.id.in_(ids),
                    )
                )
            )
            .scalars()
            .all()
        )
    return vms, list(data.get("jobs", [])), True


# ------------------------------------------------------------------ job runner


async def _refresh_queue_depth(session: AsyncSession) -> None:
    for status in (JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.FAILED):
        count = (
            await session.execute(
                select(func.count()).select_from(ProvisioningJob).where(
                    ProvisioningJob.status == status
                )
            )
        ).scalar_one()
        QUEUE_DEPTH.labels(status=status.value).set(int(count))


async def _claim(session: AsyncSession, job_id: int, worker_id: str) -> ProvisioningJob | None:
    now = _utcnow()
    result = await session.execute(
        update(ProvisioningJob)
        .where(
            ProvisioningJob.id == job_id,
            ProvisioningJob.status == JobStatus.QUEUED,
            ProvisioningJob.available_at <= now,
        )
        .values(status=JobStatus.RUNNING, attempts=ProvisioningJob.attempts + 1, started_at=now)
    )
    if rowcount(result) != 1:
        return None
    await session.commit()
    job = (
        await session.execute(select(ProvisioningJob).where(ProvisioningJob.id == job_id))
    ).scalar_one()
    session.add(
        JobAttempt(
            job_id=job.id,
            attempt_no=job.attempts,
            status=JobStatus.RUNNING,
            worker_id=worker_id,
        )
    )
    await session.commit()
    return job


async def _finish_attempt(
    session: AsyncSession,
    job: ProvisioningJob,
    *,
    status: JobStatus,
    error: str | None = None,
    duration_ms: int | None = None,
) -> None:
    attempt = (
        await session.execute(
            select(JobAttempt).where(
                JobAttempt.job_id == job.id, JobAttempt.attempt_no == job.attempts
            )
        )
    ).scalar_one_or_none()
    if attempt:
        attempt.status = status
        attempt.error = error
        attempt.duration_ms = duration_ms
        attempt.finished_at = _utcnow()


async def process_job(
    job_id: int,
    *,
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    worker_id: str | None = None,
) -> bool:
    """Execute one job. Returns True if this worker executed it."""
    worker_id = worker_id or settings.WORKER_ID
    started = time.perf_counter()

    async with session_factory() as session:
        job = await _claim(session, job_id, worker_id)
        if job is None:
            return False
        vm = (
            await session.execute(
                select(VirtualMachine).where(VirtualMachine.id == job.virtual_machine_id)
            )
        ).scalar_one_or_none()
        if vm is None and job.virtual_machine_id is not None:
            job.status = JobStatus.FAILED
            job.finished_at = _utcnow()
            job.last_error = "Virtual machine no longer exists"
            await _finish_attempt(session, job, status=JobStatus.FAILED, error=job.last_error)
            await session.commit()
            return True

        provider = build_provider(vm.provider if vm else settings.PROVIDER, session_factory=session_factory)
        try:
            await asyncio.wait_for(
                _execute(session, job, vm, provider),
                timeout=settings.PROVISIONING_JOB_TIMEOUT_SECONDS,
            )
            duration_ms = int((time.perf_counter() - started) * 1000)
            job.status = JobStatus.SUCCEEDED
            job.finished_at = _utcnow()
            job.last_error = None
            await _finish_attempt(
                session, job, status=JobStatus.SUCCEEDED, duration_ms=duration_ms
            )
            JOB_COUNT.labels(type=job.job_type.value, status="succeeded").inc()
            JOB_DURATION.labels(type=job.job_type.value).observe(duration_ms / 1000)
            await quota_service.release(
                session, job.organization_id, QuotaRequest(jobs=1)
            )
            add_outbox(
                session,
                "provisioning.job.succeeded",
                {"job_id": job.id, "vm_id": vm.id if vm else None, "type": job.job_type.value},
            )
            await session.commit()
        except Exception as exc:  # noqa: BLE001 - classified below
            # Roll back any partially applied state change (for example a VM
            # moved to STOPPING before the provider call failed), then reload
            # the committed rows and record the failure in a clean transaction.
            await session.rollback()
            job = (
                await session.execute(
                    select(ProvisioningJob).where(ProvisioningJob.id == job_id)
                )
            ).scalar_one()
            vm = None
            if job.virtual_machine_id is not None:
                vm = (
                    await session.execute(
                        select(VirtualMachine).where(
                            VirtualMachine.id == job.virtual_machine_id
                        )
                    )
                ).scalar_one_or_none()
            retryable = not isinstance(exc, InfrastructureError) or exc.retryable
            duration_ms = int((time.perf_counter() - started) * 1000)
            message = _describe_error(exc)
            job.last_error = message
            await _finish_attempt(
                session, job, status=JobStatus.FAILED, error=message, duration_ms=duration_ms
            )
            if retryable and job.attempts < job.max_attempts:
                backoff = settings.PROVISIONING_RETRY_BASE_SECONDS * (2 ** (job.attempts - 1))
                job.status = JobStatus.QUEUED
                job.available_at = _utcnow() + timedelta(seconds=backoff)
                job.started_at = None
                JOB_RETRIES.labels(type=job.job_type.value).inc()
                JOB_COUNT.labels(type=job.job_type.value, status="retry").inc()
                logger.warning(
                    "provisioning_job_retry",
                    job_id=job.id,
                    attempt=job.attempts,
                    backoff_seconds=backoff,
                    error=message,
                )
                if vm is not None and job.job_type == JobType.CREATE:
                    vm.error_message = message
            else:
                job.status = JobStatus.FAILED
                job.finished_at = _utcnow()
                JOB_COUNT.labels(type=job.job_type.value, status="failed").inc()
                JOB_FAILURES.labels(type=job.job_type.value).inc()
                if vm is not None:
                    if job.job_type == JobType.CREATE:
                        # Only a failed create relinquishes capacity; a failed
                        # stop/restart must not mark a healthy VM as failed.
                        if vm.status not in (VMStatus.DELETED, VMStatus.FAILED):
                            lifecycle.transition(
                                session,
                                vm,
                                VMStatus.FAILED,
                                reason="provisioning failed",
                                error_detail=message,
                            )
                        await _release_vm_resources(
                            session, vm, reason="provisioning exhausted retries"
                        )
                    else:
                        vm.error_message = message
                    audit.record(
                        session,
                        action=f"vm.{job.job_type.value}_failed",
                        resource_type="virtual_machine",
                        resource_id=vm.id,
                        organization_id=vm.organization_id,
                        outcome=AuditOutcome.FAILURE,
                        details={"error": message, "job_id": job.id},
                    )
                add_outbox(
                    session,
                    "provisioning.job.failed",
                    {"job_id": job.id, "error": message},
                )
            await quota_service.release(session, job.organization_id, QuotaRequest(jobs=1))
            await session.commit()
            logger.error(
                "provisioning_job_failed",
                job_id=job.id,
                attempts=job.attempts,
                error=message,
            )
        finally:
            await provider.close()

    async with session_factory() as refresh_session:
        await _refresh_queue_depth(refresh_session)
    return True


def _describe_error(exc: Exception) -> str:
    if isinstance(exc, asyncio.TimeoutError):
        return "Provisioning timed out"
    if isinstance(exc, InfrastructureError):
        return exc.message
    return f"{type(exc).__name__}: {exc}"[:500]


async def _execute(
    session: AsyncSession,
    job: ProvisioningJob,
    vm: VirtualMachine | None,
    provider,  # noqa: ANN001
) -> None:
    if vm is None:
        raise NotFound("Virtual machine not found")

    if job.job_type == JobType.CREATE:
        if vm.provider_instance_id:
            # Already created (at-least-once retry after a late ack).
            lifecycle.transition(session, vm, VMStatus.RUNNING, reason="already provisioned")
            return
        if vm.status in (VMStatus.REQUESTED, VMStatus.QUEUED, VMStatus.FAILED, VMStatus.PROVISIONING):
            lifecycle.transition(session, vm, VMStatus.PROVISIONING, reason="worker started")
        node = (
            await session.execute(select(ComputeNode).where(ComputeNode.id == vm.node_id))
        ).scalar_one()
        spec = InstanceSpec(
            name=vm.name,
            vcpu=vm.vcpu,
            memory_mb=vm.memory_mb,
            disk_gb=vm.disk_gb,
            image=vm.image,
            node_ref=node.provider_node_ref or node.name,
            region=vm.region,
            availability_zone=vm.availability_zone,
            ssh_public_key=vm.ssh_public_key,
            metadata=vm.metadata_json,
            tags=vm.tags,
        )
        info = await provider.create_instance(spec, request_key=f"vm:{vm.id}:create")
        vm.provider_instance_id = info.instance_id
        vm.public_ip = info.ip_address
        vm.error_message = None
        reservation = (
            await session.execute(
                select(ResourceReservation)
                .where(
                    ResourceReservation.virtual_machine_id == vm.id,
                    ResourceReservation.state == ReservationState.HELD,
                )
                .order_by(ResourceReservation.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if reservation:
            reservation.state = ReservationState.COMMITTED
        lifecycle.transition(session, vm, VMStatus.RUNNING, reason="provider reported running")
        audit.record(
            session,
            action="vm.provisioned",
            resource_type="virtual_machine",
            resource_id=vm.id,
            organization_id=vm.organization_id,
            details={"provider": provider.name, "instance_id": info.instance_id},
        )
        add_outbox(
            session,
            "vm.running",
            {"vm_id": vm.id, "organization_id": vm.organization_id, "instance_id": info.instance_id},
        )
        return

    if vm.status == VMStatus.DELETED:
        return

    if job.job_type == JobType.START:
        lifecycle.transition(session, vm, VMStatus.RESTARTING, reason="start requested")
        await provider.start_instance(vm.provider_instance_id or "")
        lifecycle.transition(session, vm, VMStatus.RUNNING, reason="instance started")
    elif job.job_type == JobType.STOP:
        lifecycle.transition(session, vm, VMStatus.STOPPING, reason="stop requested")
        await provider.stop_instance(vm.provider_instance_id or "")
        lifecycle.transition(session, vm, VMStatus.STOPPED, reason="instance stopped")
    elif job.job_type == JobType.RESTART:
        lifecycle.transition(session, vm, VMStatus.RESTARTING, reason="restart requested")
        await provider.restart_instance(vm.provider_instance_id or "")
        lifecycle.transition(session, vm, VMStatus.RUNNING, reason="instance restarted")
    elif job.job_type == JobType.DELETE:
        if vm.status != VMStatus.DELETING:
            lifecycle.transition(session, vm, VMStatus.DELETING, reason="delete requested")
        if vm.provider_instance_id:
            await provider.delete_instance(vm.provider_instance_id)
        await _release_vm_resources(session, vm, reason="virtual machine deleted")
        lifecycle.transition(session, vm, VMStatus.DELETED, reason="instance deleted")
        vm.deleted_at = _utcnow()
        audit.record(
            session,
            action="vm.deleted",
            resource_type="virtual_machine",
            resource_id=vm.id,
            organization_id=vm.organization_id,
            details={"name": vm.name},
        )
        add_outbox(
            session,
            "vm.deleted",
            {"vm_id": vm.id, "organization_id": vm.organization_id},
        )
    else:  # pragma: no cover - guarded by enum
        raise ValueError(f"Unsupported job type {job.job_type}")


async def cancel_job(session: AsyncSession, job: ProvisioningJob) -> ProvisioningJob:
    if job.status != JobStatus.QUEUED:
        raise Conflict("Only queued jobs can be cancelled safely")
    job.status = JobStatus.CANCELLED
    job.finished_at = _utcnow()
    await quota_service.release(session, job.organization_id, QuotaRequest(jobs=1))
    if job.job_type == JobType.CREATE and job.virtual_machine_id:
        vm = (
            await session.execute(
                select(VirtualMachine).where(VirtualMachine.id == job.virtual_machine_id)
            )
        ).scalar_one_or_none()
        if vm is not None and vm.status in (VMStatus.REQUESTED, VMStatus.QUEUED):
            await _release_vm_resources(session, vm, reason="job cancelled")
            lifecycle.transition(session, vm, VMStatus.FAILED, reason="provisioning cancelled")
            vm.deleted_at = _utcnow()
    await session.commit()
    return job


async def next_queued_job(session: AsyncSession) -> int | None:
    return (
        await session.execute(
            select(ProvisioningJob.id)
            .where(
                ProvisioningJob.status == JobStatus.QUEUED,
                ProvisioningJob.available_at <= _utcnow(),
            )
            .order_by(ProvisioningJob.available_at, ProvisioningJob.id)
            .limit(1)
        )
    ).scalar_one_or_none()


def _describe_vm(vm: VirtualMachine) -> dict:
    return {"id": vm.id, "name": vm.name, "status": vm.status.value}
