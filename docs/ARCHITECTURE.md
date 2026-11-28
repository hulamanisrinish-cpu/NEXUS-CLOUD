# Architecture

## 1. Shape of the system

NEXUS CLOUD is a **modular monolith**: one deployable API image, one worker image (same code, different entrypoint),
and a PostgreSQL database as the only source of truth. This is deliberate. The coordination problems that make cloud
control planes interesting — quota races, job ownership, reconciliation, idempotency — are all solved *in the database*,
not by a distributed consensus layer. Splitting the monolith later is a deployment exercise rather than a redesign.

```mermaid
flowchart TB
    subgraph Edge
        NG[nnginx / ingress]
    end
    subgraph App["API process"]
        MW[Request context middleware<br/>request id · trace id · logging · metrics]
        RT[API v1 router]
        SVC[Services]
        RD[(Redis)]
    end
    subgraph Data
        DB[(PostgreSQL)]
    end
    subgraph Async["Worker process"]
        WK[Job loop]
        PL[Provider layer]
    end
    subgraph Ext["Infrastructure"]
        PX[Proxmox VE]
        SIM[(simulated_instances)]
    end

    NG --> MW --> RT --> SVC
    SVC --> DB
    SVC --> RD
    SVC -->|enqueue| DB
    WK -->|claim job| DB
    WK --> PL
    PL --> PX
    PL --> SIM
```

### Layers

| Layer | Responsibility | May depend on |
| --- | --- | --- |
| `app/api/v1/endpoints` | HTTP parsing, status codes, dependency wiring | schemas, services |
| `app/schemas` | Request/response contracts and field validation | models/enums, pydantic |
| `app/services` | All business rules and invariants | models, core, providers |
| `app/models` | SQLAlchemy 2.0 mappings and enums | core |
| `app/core` | Config, database, security primitives, errors, logging, metrics | — |
| `app/providers` | Infrastructure abstraction (`mock`, `proxmox`) | core |
| `app/worker` | Job execution loop, Celery app and tasks | services |

`services/` never imports `api/`. That rule is what keeps the domain testable without HTTP and lets the worker reuse
exactly the same code paths as the API.

## 2. Tenancy model

```mermaid
erDiagram
    users ||--o{ memberships : "belongs to"
    organizations ||--o{ memberships : "has"
    roles ||--o{ memberships : "grants"
    roles ||--o{ role_permissions : ""
    permissions ||--o{ role_permissions : ""
    organizations ||--|| quotas : "has one"
    organizations ||--o{ virtual_machines : ""
    organizations ||--o{ compute_nodes : ""
    organizations ||--o{ networks : ""
    organizations ||--o{ volumes : ""
    organizations ||--o{ api_keys : ""
    organizations ||--o{ audit_events : ""
```

Three levels of authorization coexist and must all agree:

1. **Authentication** — who is calling (JWT subject or API-key owner).
2. **Tenant resolution** — which organization the request applies to, from `X-Organization-Id`, validated against the
   caller's memberships (platform administrators may select any organization).
3. **Permission check** — the role's permission keys must include the action (`vm:create`, `quota:manage`, …), and the
   service must additionally verify object ownership (a VM id from another tenant is `404`, not `403`, to avoid
   existence leaks).

Compute nodes are platform-owned: only platform administrators can register or mutate them, because they represent
shared physical capacity. Every other resource is tenant-owned.

## 3. Request flow — creating a virtual machine

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as API
    participant Q as Domains
    participant D as PostgreSQL
    participant W as Worker
    participant P as Provider

    C->>A: POST /api/v1/vms (Idempotency-Key)
    A->>D: look up idempotency record
    alt replay
        A-->>C: stored response, idempotent_replay=true
    else new request
        A->>A: validate schema (name, image, region, AZ, memory multiple)
        A->>D: BEGIN
        A->>D: UPDATE quotas SET used_* = used_* + n WHERE used_* + n <= max_*
        A->>D: UPDATE compute_nodes SET reserved_* = reserved_* + n WHERE free >= n
        A->>D: INSERT virtual_machines (queued)
        A->>D: INSERT provisioning_jobs (queued)
        A->>D: INSERT outbox_events
        A->>D: INSERT audit_events
        A->>D: INSERT idempotency_records
        A->>D: COMMIT
        A-->>C: 201 {virtual_machines, jobs}
        W->>D: claim job (CAS: UPDATE … WHERE status='queued')
        W->>P: create_instance(idempotency_key)
        P-->>W: provider instance id
        W->>D: vm.status = running, node reservations confirmed, job succeeded
        W->>D: publish outbox event
    end
```

Two properties matter here and are enforced by the schema rather than by application ordering:

- **Nothing is half-created.** Quota, capacity, VM, job, audit and idempotency rows commit together, so a failure before
  `COMMIT` leaves no charges behind.
- **The client's retry is free.** The idempotency record stores the response for the same key + payload hash; a
  conflicting payload with the same key is rejected.

## 4. Execution modes

| Mode | How jobs run | When to use |
| --- | --- | --- |
| `inline` (default) | A background asyncio task inside the API process polls the queue | Single-container deployments, development, demos |
| `celery` | Celery workers consume `nexus.process_provisioning_job`; beat schedules `enqueue_due_jobs`, `publish_outbox` | Production Compose/Kubernetes deployments |

Both modes claim jobs with the same conditional update, so they are interchangeable and can run simultaneously during a
migration. See [PROVISIONING_WORKFLOW](PROVISIONING_WORKFLOW.md).

## 5. Provider abstraction

`app/providers/base.py` defines the contract:

```python
class ComputeProvider(Protocol):
    async def create_instance(...) -> ProviderInstance
    async def start_instance(...) -> None
    async def stop_instance(...) -> None
    async def delete_instance(...) -> None
    async def describe_instance(...) -> ProviderInstance | None
    async def list_instances(...) -> list[ProviderInstance]
    async def health() -> ProviderHealth
```

- **`mock`** — deterministic simulator. Latency and failure rate are configurable
  (`MOCK_PROVIDER_LATENCY_MS`, `MOCK_PROVIDER_FAIL_RATE`). Observed state is persisted in `simulated_instances`, which is
  what makes reconciliation meaningful: desired state lives in `virtual_machines`, observed state lives in
  `simulated_instances`, and the reconciler compares two genuinely independent records.
- **`proxmox`** — Proxmox VE API client using API tokens. Unit-tested against mocked HTTP. **Not verified against a live
  cluster** — see [BENCHMARKS](BENCHMARKS.md) and the verification report.

## 6. Concurrency model

The API is async end to end (SQLAlchemy async engine, `asyncpg` for PostgreSQL, `aiosqlite` for tests). Two rules keep
it correct under load:

1. **No read-modify-write for shared counters.** Quota and capacity use `UPDATE … WHERE <fits>` and check
   `rowcount == 1`. Under PostgreSQL the row lock serialises writers; under SQLite the write lock does.
2. **Job claiming is compare-and-set.** A worker updates `status='queued' → 'running'` with a `WHERE` clause on the
   previous status and its own worker id; losers see `rowcount == 0` and move on.

Tests that exercise this are listed in [TESTING](TESTING.md) (`test_quota.py`, `test_provisioning.py`).

## 7. Failure philosophy

- **Fail closed on authorization, fail open on observability.** A Redis outage disables distributed rate limiting and
  revocation but never blocks authenticated traffic; a failed audit write rolls back the mutation it describes.
- **Retries are bounded.** Three attempts by default, then the job is terminally `failed`, the VM moves to `failed`, and
  the quota reservation is released.
- **Reconciliation never deletes what it did not create.** Unexpected provider instances are reported, not removed,
  unless `RECONCILE_DELETE_UNEXPECTED` is explicitly enabled.

See [FAILURE_RECOVERY](FAILURE_RECOVERY.md) for procedures.
