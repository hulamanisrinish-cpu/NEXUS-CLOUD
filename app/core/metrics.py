"""Prometheus metric definitions.

Metric names and labels are stable; Grafana dashboards and the alert rules in
``deploy/observability`` reference them directly.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

REQUEST_COUNT = Counter(
    "nexus_api_requests_total",
    "Total HTTP requests handled by the API.",
    ["method", "route", "status"],
)
REQUEST_DURATION = Histogram(
    "nexus_api_request_duration_seconds",
    "HTTP request latency in seconds.",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
ERROR_COUNT = Counter(
    "nexus_api_errors_total",
    "HTTP responses with a 4xx/5xx status.",
    ["method", "route", "status"],
)

DB_POOL_IN_USE = Gauge(
    "nexus_db_pool_connections_in_use",
    "Checked-out database connections (0 for NullPool drivers such as SQLite).",
)

SCHEDULER_DURATION = Histogram(
    "nexus_scheduler_duration_seconds",
    "Time spent selecting a compute node for a placement request.",
    ["strategy"],
    buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.5),
)
SCHEDULER_DECISIONS = Counter(
    "nexus_scheduler_decisions_total",
    "Scheduler placement decisions.",
    ["strategy", "outcome"],
)
SCHEDULER_SCORE = Histogram(
    "nexus_scheduler_placement_score",
    "Score of the selected node (1.0 = perfectly idle).",
    ["strategy"],
    buckets=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)

QUOTA_RESERVATIONS = Counter(
    "nexus_quota_reservations_total",
    "Quota reservation attempts.",
    ["outcome"],
)
RESERVATION_GAUGE = Gauge(
    "nexus_resource_reservations",
    "Resource reservations currently held, by state.",
    ["state"],
)

JOB_COUNT = Counter(
    "nexus_provisioning_jobs_total",
    "Provisioning jobs by terminal or retry outcome.",
    ["type", "status"],
)
JOB_DURATION = Histogram(
    "nexus_provisioning_job_duration_seconds",
    "Wall-clock duration of provisioning job attempts.",
    ["type"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 300),
)
JOB_RETRIES = Counter(
    "nexus_provisioning_job_retries_total",
    "Provisioning job attempts that were rescheduled.",
    ["type"],
)
JOB_FAILURES = Counter(
    "nexus_provisioning_job_failures_total",
    "Provisioning jobs that exhausted their retry budget.",
    ["type"],
)
QUEUE_DEPTH = Gauge(
    "nexus_provisioning_queue_depth",
    "Provisioning jobs waiting to be executed.",
    ["status"],
)

VM_STATE_COUNT = Gauge(
    "nexus_virtual_machines",
    "Virtual machines currently in each lifecycle state.",
    ["state"],
)

RECONCILE_RUNS = Counter(
    "nexus_reconciliation_runs_total",
    "Reconciliation runs by outcome.",
    ["outcome"],
)
RECONCILE_ISSUES = Gauge(
    "nexus_reconciliation_open_issues",
    "Unresolved reconciliation discrepancies.",
    ["kind"],
)

PROVIDER_REQUESTS = Counter(
    "nexus_provider_requests_total",
    "Infrastructure provider operations.",
    ["provider", "operation", "outcome"],
)
PROVIDER_LATENCY = Histogram(
    "nexus_provider_request_duration_seconds",
    "Infrastructure provider operation latency.",
    ["provider", "operation"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)

RATE_LIMITED = Counter(
    "nexus_rate_limited_requests_total",
    "Requests rejected by a rate limiter.",
    ["scope"],
)
