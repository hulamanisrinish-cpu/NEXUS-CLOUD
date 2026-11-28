# Observability

## 1. Signals

| Signal | Where | Purpose |
| --- | --- | --- |
| Metrics | `GET /metrics` (Prometheus text) | rates, latencies, queue depth, capacity, reconciliation |
| Structured logs | stdout, JSON by default | per-request and per-job detail with correlation ids |
| Lifecycle events | `lifecycle_transitions`, `job_attempts`, `audit_events` | durable "what happened" record |
| Health | `/health`, `/ready`, `/api/v1/health/dependencies` | liveness, readiness, dependency status |
| Traces | W3C `traceparent` parsing; OTLP export when enabled | request correlation across services |

## 2. Metrics

All metrics are prefixed `nexus_` and defined in `app/core/metrics.py`.

**API**
- `nexus_api_requests_total{method,route,status}` — counter
- `nexus_api_request_duration_seconds{method,route}` — histogram (5ms … 10s buckets)
- `nexus_api_errors_total{method,route,status}` — 4xx/5xx counter
- `nexus_rate_limited_requests_total{scope}`
- `nexus_db_pool_connections_in_use`

**Scheduler**
- `nexus_scheduler_duration_seconds{strategy}` — histogram
- `nexus_scheduler_decisions_total{strategy,outcome}`
- `nexus_scheduler_placement_score{strategy}` — histogram

**Quota and reservations**
- `nexus_quota_reservations_total{outcome}`
- `nexus_resource_reservations{state}`

**Provisioning**
- `nexus_provisioning_jobs_total{type,status}`
- `nexus_provisioning_job_duration_seconds{type}`
- `nexus_provisioning_job_retries_total{type}`
- `nexus_provisioning_job_failures_total{type}`
- `nexus_provisioning_queue_depth{status}`

**Domain and providers**
- `nexus_virtual_machines{state}`
- `nexus_provider_requests_total{provider,operation,outcome}`
- `nexus_provider_request_duration_seconds{provider,operation}`
- `nexus_reconciliation_runs_total{outcome}`
- `nexus_reconciliation_open_issues{kind}`

## 3. Suggested alerts

| Alert | Expression (sketch) | Why |
| --- | --- | --- |
| High error ratio | `sum(rate(nexus_api_requests_total{status=~"5.."}[5m])) / sum(rate(nexus_api_requests_total[5m])) > 0.02` | user-visible failures |
| Latency regression | `histogram_quantile(0.95, sum by (le) (rate(nexus_api_request_duration_seconds_bucket[5m]))) > 1` | p95 over one second |
| Queue growing | `sum(nexus_provisioning_queue_depth) > 50` for 10m | workers not keeping up |
| Job failure spike | `increase(nexus_provisioning_job_failures_total[10m]) > 5` | provider or logic problem |
| Scheduling failures | `sum(rate(nexus_scheduler_decisions_total{outcome="no_capacity"}[10m])) > 0` | capacity exhausted |
| Reconciliation issues | `sum(nexus_reconciliation_open_issues) > 0` for 30m | drift not being addressed |
| Readiness down | `up{job="nexus-api"} == 0` | scrape target unreachable |

These are documented expressions, not shipped alerting rules; see [ROADMAP](ROADMAP.md).

## 4. Logging

```json
{
  "event": "http_request",
  "level": "info",
  "timestamp": "2026-11-28T19:40:12.384Z",
  "request_id": "0f7a…",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "method": "POST",
  "path": "/api/v1/vms",
  "status": 201,
  "duration_ms": 42.7,
  "user_id": 1,
  "organization_id": 1
}
```

- `LOG_JSON=true` (default) emits one JSON object per line; `false` uses a console renderer for local work.
- `LOG_LEVEL` controls verbosity.
- Job logs include `job_id`, `attempt`, `vm_id`, `provider` and `idempotency_key`.
- Secrets, tokens, passwords and provider credentials are never logged. Error messages are truncated and typed.

## 5. Correlation

- `X-Request-ID` is accepted from clients and echoed; otherwise a UUID is generated.
- `traceparent` is parsed for the W3C trace id and attached to logs.
- With `TRACING_ENABLED=true` and `OTEL_EXPORTER_OTLP_ENDPOINT` set, spans are exported via OTLP. Instrumentation is
  present for FastAPI/SQLAlchemy/httpx; the collector is **not** bundled in Compose, so tracing is off by default and was
  not exercised end-to-end in verification.

## 6. Dashboards

`observability/grafana/dashboards/nexus-cloud.json` ships 13 panels: request rate, error ratio, p95 latency, queue depth,
per-route rate, latency quantiles, job outcomes, job duration, scheduler decisions, scheduler latency, VMs by state,
provider latency and reconciliation issues.

Compose mounts `observability/` into Prometheus and Grafana, so `docker compose up` yields a working dashboard with no
manual import.

## 7. What is not instrumented

- Database query-level tracing (only slow-query logging above `SLOW_QUERY_MS`).
- Per-tenant metrics (labels are deliberately low-cardinality; organization ids would explode series counts).
- Frontend real-user monitoring.
- Log aggregation stack (Loki/ELK) — logs go to stdout for the platform to collect.
