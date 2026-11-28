# Failure recovery

This document is written for the person on call. Each section states the symptom, the likely cause, what the system
already does, and what a human should do.

## 1. Failure classification

| Class | Example | Blast radius |
| --- | --- | --- |
| Transient provider error | provider 503, timeout | one job retries |
| Permanent provider error | invalid template, quota at provider | one VM fails |
| Worker crash | container restart mid-job | job reclaimed after lease |
| Database unavailable | failover, connection exhaustion | all writes fail; API returns 500 with request id |
| Redis unavailable | cache node restart | rate limiting becomes per-process; revocation delayed |
| Capacity exhausted | no node fits | request rejected with `capacity_unavailable` |
| State drift | VM deleted out-of-band | reconciliation issue |

## 2. VM stuck in `provisioning`

**Symptoms:** job `running` far beyond `PROVISIONING_JOB_TIMEOUT_SECONDS`; no attempt completion.

1. Check `GET /api/v1/jobs/{id}` — the attempt history shows the last attempt's worker and start time.
2. The reaper flips expired `running` jobs back to `queued` and increments the attempt. Wait one poll interval
   (`WORKER_POLL_INTERVAL_SECONDS`).
3. If attempts are exhausted, the job is `failed` and the VM is `failed`; quota has been released. Retry by creating a
   new machine, or requeue the job (see §7).
4. Confirm the provider did not actually create the instance. Because provider calls are idempotent per key, re-running
   the create is safe: it returns the existing instance rather than making a second one.

## 3. VM stuck in `queued`

Queue depth is rising, nothing is being claimed.

- Inline mode: the background task may have died. Restart the API process; the queue survives in PostgreSQL.
- Celery mode: `celery -A app.worker.celery_app.celery_app inspect active` — check workers are connected and consuming.
  If the broker was restarted, `broker_connection_retry_on_startup` makes workers reconnect.
- Check `nexus_provisioning_queue_depth` and `nexus_provisioning_jobs_total{status="failed"}`.

## 4. Quota says full but nothing is running

Counters are denormalised. Recovery path, in order of preference:

1. `POST /api/v1/reconciliation/run` with `{"dry_run": true}` — the run reports counter drift.
2. Inspect `GET /api/v1/reconciliation/issues` for `stale_reservation` entries; expired reservations are released
   automatically on the next non-dry run.
3. Manual reconciliation: recompute `used_*` from live VMs/volumes/IP allocations and compare. This is a deliberate
   operator action, not an automatic repair, because silently rewriting counters can mask a bug.

## 5. Provider unreachable

`GET /api/v1/health/dependencies` reports the provider state. When unreachable:

- Retryable errors keep jobs in the queue with exponential backoff; nothing is lost.
- After `PROVISIONING_MAX_ATTEMPTS` the job fails terminally. The VM is `failed` and quota is returned, so the tenant is
  not charged for a machine that does not exist.
- When the provider returns, run reconciliation to detect instances created during the outage window.

## 6. Worker died with a job in flight

```mermaid
sequenceDiagram
    participant W1 as Worker A (dies)
    participant D as DB
    participant W2 as Worker B
    W1->>D: claim job (running, started_at=T)
    Note over W1: crash
    W2->>D: reaper: running AND started_at < now - timeout
    W2->>D: status = queued, attempts += 1
    W2->>D: claim job (CAS)
    W2->>W2: provider call with same idempotency key
    W2->>D: succeeded
```

No manual intervention is required unless the job was on its final attempt.

## 7. Requeueing a failed job

There is intentionally **no** public "retry" endpoint in this release. To requeue, an operator with database access runs:

```sql
UPDATE provisioning_jobs
   SET status = 'queued', attempts = 0, available_at = now(), last_error = NULL
 WHERE id = :job_id AND status = 'failed';
```

The next poller tick claims it. This is documented as SQL because a naive HTTP retry endpoint is an easy way to bypass
quota and idempotency guarantees; see [ROADMAP](ROADMAP.md).

## 8. Split between desired and observed state

Run reconciliation. Issue kinds:

| Kind | Meaning | Automatic? |
| --- | --- | --- |
| `missing_instance` | VM is `running` but the provider has no instance | reported; autoheal only if `RECONCILE_AUTOHEAL_STATE` |
| `unexpected_instance` | provider has an instance no VM claims | **never deleted** unless `RECONCILE_DELETE_UNEXPECTED` |
| `state_mismatch` | provider reports a different power state | reported; autoheal optional |
| `stale_reservation` | reservation past `expires_at` | released on non-dry runs |
| `orphaned_volume` | volume attached to a deleted VM | reported; detach is manual |

## 9. Database failover

- The API returns `500` with an error code and a request id; no partial transactions survive because everything is
  transactional.
- After failover, in-flight `running` jobs are reclaimed by the reaper on the new primary.
- Idempotency records on the failed primary are part of the same database, so a client retry after failover either replays
  the stored response or creates exactly one resource.

## 10. Post-incident checklist

1. Identify the affected organization(s) and time window from `audit_events` and `job_attempts`.
2. Verify quota counters and node reservations against live resources.
3. Run reconciliation and resolve issues, or leave them with a note.
4. Record what the metrics showed (`nexus_provisioning_job_failures_total`, retries, queue depth).
5. If the cause was a code path that skipped a release, add a regression test before closing the incident.
