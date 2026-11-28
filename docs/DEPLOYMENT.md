# Deployment

## 1. Requirements

- Python 3.12+ (3.12 and 3.14 verified locally), PostgreSQL 16 for production, Redis 7 optional but recommended,
  RabbitMQ 3.13 when using Celery.
- Node 20+ to build the console.
- No external cloud account is required: the default provider is a simulator.

## 2. Docker Compose (recommended path)

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as SECRET_KEY
docker compose up --build
```

Services and startup order:

```mermaid
flowchart LR
    PG[(postgres)] --> M[migrate<br/>alembic upgrade head]
    M --> API[api :8000]
    R[(redis)] --> API
    RMQ[(rabbitmq)] --> W[worker]
    M --> W
    API --> C[console :8080]
    API --> P[prometheus :9090]
    P --> G[grafana :3000]
```

`migrate` must exit successfully before `api` and `worker` start (`depends_on: service_completed_successfully`).
The console nginx proxies `/api`, `/health`, `/ready` and `/metrics` to `api:8000`, so the browser only ever talks to one
origin and no CORS configuration is needed in this mode.

Seed demo data once the stack is up:

```bash
docker compose exec api python scripts/seed_data.py
```

## 3. Manual production checklist

| Item | Why |
| --- | --- |
| `SECRET_KEY` set to 48+ random bytes | Startup refuses to run with the development default in production |
| `ENVIRONMENT=production` | Enables production validations and disables dev-only behaviour |
| `AUTO_CREATE_SCHEMA=false` | Migrations own the schema |
| `alembic upgrade head` run before rollout | Deterministic schema version |
| `DATABASE_URL` with `asyncpg` and a non-superuser role | Least privilege |
| `REDIS_URL` set | Distributed rate limiting and token revocation |
| TLS terminated in front of the API | Bearer tokens in transit |
| `CORS_ORIGINS` limited to your console origin | Prevent token-bearing requests from foreign origins |
| `METRICS_TOKEN` set, or `/metrics` blocked at the edge | Metrics can leak topology |
| `TRUSTED_PROXIES` limited to your ingress addresses | Prevents audit-log IP spoofing |
| Logs shipped off-host | JSON logs include request/trace/user/org ids |
| Backups of PostgreSQL | The database is the only source of truth |
| `PROVIDER=proxmox` only after validating credentials | The adapter is unit-tested, not field-verified |

## 4. Scaling

| Component | Scaling behaviour |
| --- | --- |
| API | Stateless; scale horizontally behind a load balancer. WebSocket-free, so no sticky sessions needed. |
| Workers | Scale horizontally; job claiming is a compare-and-set, so workers never double-process a job. |
| PostgreSQL | Primary + read replicas for reporting; the write path is short (single-row conditional updates). |
| Redis | Single instance for rate limiting/revocation; replace with a managed cluster if needed. |

Inline mode is **not** suitable for multi-replica API deployments: each replica would run its own worker, which is safe
but wasteful. Use `PROVISIONING_MODE=celery` with dedicated workers.

## 5. Operating the worker

```bash
# Celery worker with periodic tasks
celery -A app.worker.celery_app.celery_app worker --beat --loglevel=INFO --concurrency=4
```

Only one beat instance should run; running beat in every worker replica schedules duplicate ticks (tasks are idempotent,
but it is noise).

## 6. Zero-downtime changes

- Schema changes follow expand/contract: add nullable columns, backfill, switch reads, then drop in a later release.
- The API tolerates running against the previous schema for one release because migrations are additive first.
- In-flight jobs store their payload; changing job semantics requires a new job type rather than editing old rows.

## 7. Observability wiring

Prometheus scrapes `api:8000/metrics` (`observability/prometheus.yml`). Grafana provisions the datasource and the
`NEXUS CLOUD — control plane` dashboard from `observability/grafana/`. See [OBSERVABILITY](OBSERVABILITY.md) for the
metric list and suggested alerts.

## 8. Backup and restore

```bash
docker compose exec -T postgres pg_dump -U nexus nexus | gzip > nexus-$(date +%F).sql.gz
gunzip -c nexus-2026-11-28.sql.gz | docker compose exec -T postgres psql -U nexus nexus
```

Redis holds only ephemeral state (rate-limit counters, revocation deny-list); losing it degrades safety features but does
not lose data.

## 9. Known deployment limitations

- No Kubernetes manifests or Helm chart are included.
- No automated TLS certificate provisioning.
- No database connection pooling proxy (PgBouncer) configuration; the app pools per process.
- The Proxmox adapter has not been verified against a live cluster; treat first use as a staging exercise.
