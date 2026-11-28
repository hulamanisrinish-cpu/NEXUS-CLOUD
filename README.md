# NEXUS CLOUD

**A multi-tenant cloud infrastructure control plane — VM orchestration with real scheduling, quotas, durable
provisioning, reconciliation, observability and an operator console.**

NEXUS CLOUD is a production-shaped reference implementation of the control-plane layer behind an IaaS product: tenants
request virtual machines, a scheduler places them on capacity-accounted compute nodes, quotas are enforced atomically,
a durable job queue drives provider calls with retries and idempotency, and a reconciliation loop continuously compares
desired state with observed state.

> **Honest scope statement.** The provider layer ships with a fully simulated **mock provider** (default) and a real
> **Proxmox VE API adapter**. The Proxmox adapter is covered by unit tests against mocked HTTP; it has **not** been
> verified against a live Proxmox cluster. No benchmark numbers in this repository are invented — see
> [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) for what was measured and what was not.

![Dashboard](docs/screenshots/01-dashboard.png)

| Virtual machines | Scheduler comparison |
| --- | --- |
| ![Virtual machines](docs/screenshots/02-virtual-machines.png) | ![Scheduler comparison](docs/screenshots/03-scheduler.png) |

*Screenshots captured from the running console against seeded demo data (mock provider).*

---

## Why this exists

The starting point was an MIT-licensed FastAPI "management API" template. Rather than bolt features onto a CRUD
service, the domain was rebuilt around the problems that make infrastructure control planes hard:

| Problem | What NEXUS CLOUD does |
| --- | --- |
| Two tenants racing for the last CPU core | Quota and capacity reservations use conditional `UPDATE … WHERE used + n <= limit`; the database decides the winner |
| A worker dies mid-provisioning | Jobs are database rows claimed with a compare-and-set, with attempt history, timeouts and bounded retries |
| A retried provider call duplicates a VM | Provider operations carry deterministic idempotency keys and are reconciled against observed state |
| An operator restarts a machine that is already booting | A single lifecycle state machine validates every transition and records it |
| "Is production healthy?" needs five dashboards | First-class Prometheus metrics, request-ID correlation, structured JSON logs, live readiness probes |
| Nobody knows what the API actually guarantees | Versioned API, typed schemas, error envelope, 79 tests and documentation that separates *implemented* from *aspirational* |

---

## Architecture at a glance

```mermaid
flowchart LR
    subgraph Client
        C[React console]
        CLI[API consumers / CI]
    end
    subgraph ControlPlane["Control plane (FastAPI)"]
        API[API v1<br/>auth · RBAC · quotas · audit]
        SCH[Scheduler<br/>4 strategies]
        LC[Lifecycle<br/>state machine]
        REC[Reconciler]
    end
    subgraph Data
        PG[(PostgreSQL)]
        RD[(Redis)]
    end
    subgraph Async["Async execution"]
        Q[[Job queue<br/>inline worker or Celery]]
        OB[[Outbox]]
    end
    subgraph Providers
        MOCK[Mock provider<br/>simulated]
        PV[Proxmox VE adapter]
    end

    C --> API
    CLI --> API
    API --> SCH
    API --> LC
    API --> PG
    API --> RD
    SCH --> PG
    LC --> Q
    Q --> PG
    Q --> OB
    Q --> MOCK
    Q --> PV
    REC --> PG
    REC --> MOCK
    REC --> PV
```

Deeper: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · data model: [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md)
· API: [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md).

---

## Feature overview

**Multi-tenancy & identity**
- Organizations with per-tenant quotas, membership, roles and audit trail
- Argon2id password hashing, short-lived access tokens, rotating refresh tokens with reuse detection
- JWT `iss`/`aud`/`jti` validation, per-session revocation, optional Redis-backed denylist
- 5 roles (`platform_admin`, `org_owner`, `org_admin`, `infra_operator`, `viewer`), explicit permission keys
- Organization-scoped API keys with scoped permissions and hashed storage
- Tenant isolation enforced in the query layer, plus object-level authorization in services

**Virtual machine lifecycle**
- States: `requested → queued → provisioning → running → stopping → stopped → deleting → deleted`, plus `failed`
- Every transition validated by one state machine and recorded in `lifecycle_transitions`
- Power operations, resize (quota and capacity adjusted transactionally), soft delete

**Scheduling**
- Four strategies: `first_fit`, `best_fit`, `spread`, `resource_aware` (weighted scoring)
- Hard constraints: lineup status, region/AZ, free capacity, anti-affinity tags
- Optional oversubscription factors, off by default; reservation TTL with reclaim
- `/scheduler/preview` compares all four strategies live without reserving anything

**Provisioning**
- Database-backed queue with compare-and-set job claiming and worker identity
- Idempotency keys for client requests *and* provider operations
- Exponential backoff, attempt history, job timeouts, cancellation, transactional outbox for events
- Two execution modes: in-process worker (`inline`) or Celery workers with beat

**Networking & storage**
- Networks, CIDR-validated subnets, gateway-aware IPAM, public/private allocations against quota
- Security-group metadata with validated rule objects
- Volumes with quota reservation, cross-tenant-safe attach/detach, snapshot metadata

**Operations**
- Reconciliation of desired vs observed state, with issue tracking and conservative auto-heal
- Prometheus metrics, JSON logs, request/trace correlation, `/health`, `/ready`, `/metrics`
- React + TypeScript console: 17 screens covering every operator workflow

---

## Quick start

### Option A — Docker Compose (full stack)

```bash
cp .env.example .env          # set SECRET_KEY
docker compose up --build
```

| Service | URL |
| --- | --- |
| Console | http://localhost:8080 |
| API docs (Swagger) | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (`admin` / `nexus`, change it) |

The `migrate` service applies Alembic migrations before the API starts, the API runs with Celery workers and RabbitMQ,
and the console is served by nginx with `/api` proxied to the API container.

### Option B — local development

```bash
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
pip install -e ".[dev]"

cp .env.example .env
# For a zero-dependency local run, use SQLite:
#   DATABASE_URL=sqlite+aiosqlite:///./nexus.db
#   AUTO_CREATE_SCHEMA=true

alembic upgrade head
python scripts/seed_data.py
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173, proxies /api to 127.0.0.1:8000
```

### Demo credentials (seeded data)

| User | Password | Role |
| --- | --- | --- |
| `owner@acme.dev` | `NexusDemo123!` | org owner of *Acme Cloud* |
| `admin@nexuscloud.dev` | `NexusAdmin123!` | platform administrator |
| `ops@acme.dev` | `NexusDemo123!` | infrastructure operator |
| `viewer@acme.dev` | `NexusDemo123!` | viewer |

The seed creates three **mock** compute nodes, a network with subnets, a volume and three machines. All machine state is
**simulated** by the mock provider; nothing is provisioned on real hardware.

---

## Using the API

```bash
# 1. authenticate
curl -s http://127.0.0.1:8000/api/v1/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"owner@acme.dev","password":"NexusDemo123!"}'

# 2. create a machine (organization via header, idempotency via key)
curl -s http://127.0.0.1:8000/api/v1/vms \
  -H "authorization: Bearer $TOKEN" \
  -H "X-Organization-Id: 1" \
  -H "Idempotency-Key: 6f1c2a4e-demo-request" \
  -H 'content-type: application/json' \
  -d '{"name":"web-01","vcpu":2,"memory_mb":2048,"disk_gb":40,"image":"ubuntu-24.04"}'
```

Errors are always the same envelope:

```json
{ "error": { "code": "quota_exceeded", "message": "vCPU quota exceeded", "details": {}, "request_id": "…" } }
```

Full endpoint reference: [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md).

---

## Quality gates

```bash
ruff check app tests          # lint
ruff format --check app tests # formatting
mypy app                      # strict-ish typing on 65 modules
pytest -q                     # 79 tests: auth, tenancy, lifecycle, concurrency, scheduler,
                              # provisioning, reconciliation, networking, storage, RBAC,
                              # health, provider adapters, migrations
cd frontend && npm run build  # tsc -b + vite build
```

CI runs backend checks against **both SQLite and PostgreSQL**, applies and rolls back migrations, runs `bandit` and
`pip-audit`, builds both images and type-checks/builds the console.

---

## Project layout

```
app/
  api/v1/endpoints/     auth, organizations, vms, compute-nodes, quotas, jobs,
                        networks, volumes, audit-events, reconciliation, scheduler,
                        dashboard, health
  core/                 config, database, security, errors, logging, metrics, pagination
  models/               SQLAlchemy 2.0 models and enums
  schemas/              Pydantic request/response models
  services/             tenancy, rbac, quota, scheduler, lifecycle, provisioning,
                        reconciliation, networking, storage, audit, dashboard
  providers/            provider protocol, mock, proxmox
  worker/               inline runner, celery app and tasks
alembic/                initial schema migration
frontend/               React 18 + TypeScript + Tailwind console (17 screens)
observability/          Prometheus scrape config, Grafana provisioning + dashboard
docker/                 API image (multi-stage, non-root)
tests/                  12 modules, 79 tests
docs/                   architecture, design, operations and verification docs
scripts/                seed data, load test
```

---

## Documentation

| Document | Contents |
| --- | --- |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Layering, tenancy model, request and job flows |
| [DATABASE_DESIGN](docs/DATABASE_DESIGN.md) | Tables, constraints, indexes, invariants |
| [API_REFERENCE](docs/API_REFERENCE.md) | Every endpoint, headers, errors, examples |
| [SECURITY](docs/SECURITY.md) | Threat model, controls, known gaps |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | Local, Compose, production checklist, scaling |
| [PROVISIONING_WORKFLOW](docs/PROVISIONING_WORKFLOW.md) | Queue, retries, idempotency, outbox |
| [SCHEDULER_DESIGN](docs/SCHEDULER_DESIGN.md) | Strategies, scoring, constraints, concurrency |
| [FAILURE_RECOVERY](docs/FAILURE_RECOVERY.md) | Failure modes and recovery procedures |
| [OBSERVABILITY](docs/OBSERVABILITY.md) | Metrics, logs, tracing, alerting |
| [TESTING](docs/TESTING.md) | Test strategy, concurrency tests, fixtures |
| [BENCHMARKS](docs/BENCHMARKS.md) | What was measured, on what hardware, and limits |
| [ROADMAP](docs/ROADMAP.md) | Deliberate omissions and next steps |
| [AUDIT](docs/AUDIT_INHERITED_CODEBASE.md) | What was inherited, kept, replaced |
| [FINAL_VERIFICATION_REPORT](docs/FINAL_VERIFICATION_REPORT.md) | Evidence, commands, honest status |

Screenshots of the console live in [`docs/screenshots/`](docs/screenshots/).

---

## Attribution and licence

This project is distributed under the **MIT licence**. The original copyright notice from the inherited
`fastapi-management-api` template is retained verbatim in [`LICENSE`](LICENSE); new work is attributed in
[`NOTICE`](NOTICE). See [`docs/AUDIT_INHERITED_CODEBASE.md`](docs/AUDIT_INHERITED_CODEBASE.md) for exactly which parts
are inherited and which are new.
