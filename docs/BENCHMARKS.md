# Benchmarks

Every number on this page was produced by `scripts/benchmark.py` on the machine described below. No figure here is
estimated, extrapolated, or copied from a vendor. Where something was not measured, it says so.

## 1. Method

```bash
PYTHONPATH=. python scripts/benchmark.py
```

The script:

1. boots the real ASGI app against a temporary **file-backed SQLite** database via `TestClient` (in-process, no network,
   no TLS, no reverse proxy),
2. registers a user and an organization, promotes the user to platform administrator, registers three mock compute nodes
   (64 vCPU / 256 GB / 4 TB each),
3. issues sequential requests and records wall-clock latency around each call,
4. reports p50, p95 and max.

Because SQLite serialises writes, the write numbers are a **lower bound on concurrency** and an **upper bound on
latency** relative to PostgreSQL with a warm pool — but they are the honest numbers for this configuration.

## 2. Environment

| Item | Value |
| --- | --- |
| CPU | Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (laptop-class, 4 cores / 8 threads) |
| OS | Windows 11, Git Bash |
| Python | 3.14.8 |
| Database | SQLite (file), no connection pool contention |
| Provider | `mock` (no external I/O) |
| Worker | inline mode running in the same process |
| Logging | enabled at INFO, JSON |
| Rate limiting | disabled for the run |

## 3. Results

| Operation | Samples | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| `POST /api/v1/scheduler/preview` (all four strategies) | 200 | **37.3 ms** | 53.3 ms | 195.1 ms |
| `GET /api/v1/vms?page_size=50` | 100 | **31.2 ms** | 40.3 ms | 62.5 ms |
| `GET /api/v1/dashboard/summary` | 100 | **38.1 ms** | 44.3 ms | 66.3 ms |
| `GET /api/v1/jobs?page_size=50` | 100 | **31.0 ms** | 36.5 ms | 62.8 ms |
| `POST /api/v1/vms` (create + quota + capacity + job + audit + outbox) | 30 | **76.6 ms** | 88.9 ms | 92.5 ms |
| `POST /api/v1/vms` idempotent replay (stored response) | 50 | **31.8 ms** | 37.3 ms | 38.9 ms |

### How to read these numbers

- **The floor is high (~30 ms) for a trivial read.** That is the cost of the full request pipeline in this environment:
  bearer-token decoding, membership and permission resolution, organization scoping, async session setup on SQLite, and
  INFO-level structured logging — all in one process with the GIL, on a laptop. A production deployment with
  `LOG_LEVEL=WARNING`, PostgreSQL and a warm pool should be materially faster per operation, but **that was not
  measured**, so no claim is made.
- **Scheduler preview ≈ a read.** Evaluating four strategies over three nodes costs roughly the same as a list query,
  which is what the `O(n)` design predicts. It is not a provisioning benchmark.
- **Create is ~2.4× a read.** The extra cost is the transaction that performs five writes (quota, capacity, VM, job,
  audit/outbox/idempotency) and the scheduler pass before it.
- **Idempotent replay is as cheap as a read.** The replay returns the stored response without touching the provider or
  creating resources — which is the point of the feature.

## 4. What was *not* benchmarked

| Not measured | Why it matters |
| --- | --- |
| Throughput under concurrency (req/s at N clients) | `TestClient` is sequential; no load generator was run |
| PostgreSQL numbers | No PostgreSQL instance was benchmarked in this environment |
| Celery + RabbitMQ job latency | Compose stack was not load-tested |
| Proxmox provider latency | No live cluster available; adapter is unit-tested with mocked HTTP |
| Long-running soak / memory growth | Not performed |
| Frontend performance (bundle, TTI) | Only build size was observed: 694 kB JS, 27 kB CSS (192 kB / 5.4 kB gzip) |
| Multi-replica API behaviour | Single process only |

## 5. Reproducing

```bash
python -m venv .venv && source .venv/Scripts/activate
pip install -e ".[dev]"
PYTHONPATH=. python scripts/benchmark.py
```

Report the CPU model and commit alongside any number you publish. Comparisons across machines are meaningless without
both.
