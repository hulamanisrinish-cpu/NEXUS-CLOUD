# Provisioning workflow

Provisioning is the heart of the control plane: a request must become real infrastructure exactly once, even across
crashes, retries and redeploys.

## 1. Job lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: claimed (CAS)
    queued --> cancelled: user cancels
    running --> succeeded: provider call ok
    running --> queued: retryable error\n(backoff, attempts < max)
    running --> failed: retries exhausted\nor non-retryable error
    running --> queued: worker lost,\nlease expired
    failed --> queued: manual requeue
    succeeded --> [*]
    cancelled --> [*]
```

## 2. Enqueue is part of the mutation

Creating a VM writes, in one transaction:

1. `quotas` usage increment (conditional),
2. `compute_nodes` reservation (conditional),
3. `virtual_machines` row (`queued`),
4. `provisioning_jobs` row (`queued`, with payload and `max_attempts`),
5. `outbox_events` row,
6. `audit_events` row,
7. `idempotency_records` row.

Either all seven exist or none do. There is no window in which a customer is charged quota for a job that was never
recorded, and no window in which a job exists for a VM that does not.

## 3. Claiming work

```sql
UPDATE provisioning_jobs
   SET status = 'running', worker_id = :worker, started_at = now()
 WHERE id = (
        SELECT id FROM provisioning_jobs
         WHERE status = 'queued' AND available_at <= now()
         ORDER BY available_at
         FOR UPDATE SKIP LOCKED   -- omitted on SQLite
         LIMIT 1)
   AND status = 'queued';
```

The outer `AND status = 'queued'` is the compare-and-set. If another worker won, `rowcount` is 0 and this worker polls
again. Each claim writes a `job_attempts` row so retries are auditable.

SQLite has no `SKIP LOCKED`; the dialect branch drops it, and the write lock serialises competing workers instead.

## 4. Execution

```python
async def execute(job):
    vm = await load_vm(job)
    idem = f"{job.job_type}:{vm.id}:{vm.provider_instance_key}"
    match job.job_type:
        case "create":   await provider.create_instance(..., idempotency_key=idem)
        case "start":    await provider.start_instance(...)
        case "stop":     await provider.stop_instance(...)
        case "restart":  await provider.restart_instance(...)
        case "delete":   await provider.delete_instance(...)
    await transitions.apply(vm, target_status, reason="provisioning")
```

Three guarantees:

- **Idempotent provider calls.** `idempotency_key` is deterministic per VM and operation. A retried create with the same
  key returns the existing instance instead of a duplicate (the mock provider implements this by key; the Proxmox adapter
  derives names deterministically and treats "already exists" as success).
- **State changes go through the state machine.** A worker cannot mark a VM `running` from `deleted`; the transition is
  rejected.
- **Reservations become allocations.** When a create succeeds, the reservation is confirmed; on terminal failure it is
  released and the VM moves to `failed` with an error message visible in the console.

## 5. Retries and backoff

| Setting | Default | Meaning |
| --- | --- | --- |
| `PROVISIONING_MAX_ATTEMPTS` | 3 | Total attempts before terminal failure |
| `PROVISIONING_RETRY_BASE_SECONDS` | 2 | Exponential base: 2s, 4s, 8s… (0 in tests) |
| `PROVISIONING_JOB_TIMEOUT_SECONDS` | 300 | Lease timeout; expired `running` jobs are reclaimable |

Errors are classified: transport errors, timeouts and 5xx are retryable; validation and permanent provider rejections are
not, and fail immediately with the provider message retained.

## 6. Timeouts and worker loss

A worker that dies while holding a job leaves it `running` with a stale `started_at`. The queue reaper (called by the
poller and by the Celery beat task) flips expired `running` jobs back to `queued`, increments the attempt counter and
records the reason in `job_attempts`. Because provider calls are idempotent per key, re-execution is safe.

## 7. Cancellation

`POST /jobs/{id}/cancel` is allowed only from `queued`. It moves the job to `cancelled`, releases quota and capacity, and
moves the VM to `failed` with reason `cancelled`. Running jobs must be stopped via the VM power action, because a
provider call already in flight cannot be safely interrupted mid-flight.

## 8. Transactional outbox

Domain events are written to `outbox_events` in the same transaction as the state change. A publisher loop (Celery beat
`nexus.publish_outbox`, or the inline worker) reads unpublished rows, dispatches them, and marks `published_at`.

This avoids the classic dual-write bug: no event is emitted for a rolled-back change, and no committed change silently
loses its event.

## 9. Two runtimes, one queue

```mermaid
flowchart LR
    A[API] -->|transaction| DB[(provisioning_jobs)]
    DB --> I[Inline worker<br/>asyncio task]
    DB --> C[Celery worker]
    I --> P[Provider]
    C --> P
```

Both runtimes claim with the same SQL, so you can run them side by side during a migration from inline to Celery without
double-processing.

## 10. Verification

Covered by `tests/test_provisioning.py`:

- successful create moves `queued → running` and confirms reservations,
- a failing provider retries then fails the job and releases quota,
- a job claimed by a dead worker is reclaimed after the lease expires,
- two workers racing produce exactly one execution (conditional claim),
- cancelled jobs never reach the provider.
