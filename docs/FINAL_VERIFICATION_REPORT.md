# Final verification report

Date: 2026-11-28 · Platform: Windows 11, Git Bash · Python 3.14.8 · Node 20 · Database for checks: SQLite
(`sqlite+aiosqlite`)

This report states exactly what was executed, what it produced, and what remains unverified. Nothing here is inferred
from a successful build of a different thing.

## 1. Summary

| Area | Status | Evidence |
| --- | --- | --- |
| Backend test suite | **Passing** | `pytest tests -q` → exit 0, 79 tests |
| Lint | **Passing** | `ruff check app tests scripts` → all checks passed |
| Type checking | **Passing** | `mypy app` → no issues in 65 source files |
| Migrations | **Passing** | `alembic upgrade head` on an empty SQLite database → `71686a7d67ef` applied |
| Console build | **Passing** | `npm run build` → `tsc -b` + Vite build, 2166 modules, 694 kB JS / 27 kB CSS |
| Console runtime | **Verified manually** | Login, dashboard, VM list, scheduler comparison and job list rendered with seeded data (screenshots in `docs/screenshots/`) |
| Benchmark numbers | **Measured locally** | `docs/BENCHMARKS.md`, produced by `scripts/benchmark.py` on the hardware listed there |
| Docker Compose stack | **Not executed** | Images and Compose file were written and reviewed, not built or started on this machine |
| PostgreSQL test run | **Not executed locally** | CI configuration targets PostgreSQL; only SQLite was run here |
| Proxmox adapter | **Unit-tested only** | Mocked HTTP; no live cluster contact |
| Frontend E2E / a11y tests | **Not performed** | No E2E framework in the project |

## 2. Commands and results

```
$ ./.venv/Scripts/python.exe -m pytest tests -q
79 passed                                        # exit 0

$ ./.venv/Scripts/python.exe -m ruff check app tests scripts
All checks passed!                               # exit 0

$ ./.venv/Scripts/python.exe -m mypy app
Success: no issues found in 65 source files      # exit 0

$ DATABASE_URL="sqlite+aiosqlite:///./mig.db" ./.venv/Scripts/python.exe -m alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 71686a7d67ef, initial nexus cloud schema

$ cd frontend && npm run build
✓ 2166 modules transformed.
dist/index.html                   0.64 kB │ gzip:   0.39 kB
dist/assets/index-*.css          27.07 kB │ gzip:   5.40 kB
dist/assets/index-*.js          693.76 kB │ gzip: 192.85 kB
✓ built in 16.13s

$ PYTHONPATH=. ./.venv/Scripts/python.exe scripts/benchmark.py
POST /scheduler/preview (4 strategies) n=200  p50=  37.26 ms  p95=  53.31 ms
GET /vms (page 50)                     n=100  p50=  31.20 ms  p95=  40.28 ms
GET /dashboard/summary                 n=100  p50=  38.07 ms  p95=  44.28 ms
GET /jobs (page 50)                    n=100  p50=  31.04 ms  p95=  36.51 ms
POST /vms (create + enqueue)            n=30  p50=  76.64 ms  p95=  88.92 ms
POST /vms idempotent replay             n=50  p50=  31.83 ms  p95=  37.30 ms
```

## 3. Live smoke test

The API was started against a scratch SQLite database with `AUTO_CREATE_SCHEMA=true`, seeded with
`scripts/seed_data.py`, and served alongside the Vite console at `127.0.0.1:5173` with `/api` proxied to
`127.0.0.1:8000`.

Verified in the browser:

1. **Login** with `owner@acme.dev` succeeded and the console loaded the seeded organization and identity.
2. **Dashboard** showed 3 virtual machines, 0 failed jobs, quota utilisation (vCPU 8/16, memory 8192/32768 MB,
   storage 120/500 GB), three capacity bars, recent audit entries and open reconciliation issues (0).
3. **Virtual machines** listed the three seeded machines (`web-01`, `api-01`, `worker-01`) all `running`, with image,
   region, node and creation time.
4. **Scheduler comparison** evaluated all four strategies against the live inventory: each selected `mock-node-01`
   with scores (first_fit 1.000, best_fit 0.859, spread 0.853, resource_aware 0.888) and reported feasible/evaluated
   counts and latency for each. Nothing was reserved.
5. **Provisioning jobs** listed the two completed jobs as `succeeded` with 1/3 attempts.

Screenshots (captured from the running console, not mocked):

![Dashboard](screenshots/01-dashboard.png)
![Virtual machines](screenshots/02-virtual-machines.png)
![Scheduler comparison](screenshots/03-scheduler.png)
![Provisioning jobs](screenshots/04-provisioning-jobs.png)

The demo servers were stopped after capture; no long-running process was left behind.

## 4. What remains unverified — with specifics

1. **Proxmox VE adapter.** Request construction, authentication headers, "already exists" handling and error mapping are
   unit-tested against a mocked HTTP transport (`tests/test_providers.py`). No Proxmox host was contacted, so template
   names, storage ids, task polling behaviour and TLS configuration in a real cluster are unverified.
2. **Docker images and Compose stack.** `docker/Dockerfile`, `frontend/Dockerfile` and `docker-compose.yml` were written
   but not built or run here. CI has a job that builds both images; that job has not executed in this environment.
3. **PostgreSQL.** The suite ran on SQLite. The code branches for PostgreSQL (`FOR UPDATE SKIP LOCKED`) are exercised only
   in CI, not locally.
4. **Celery runtime.** `app/worker/celery_app.py` is unit-consistent and the Compose worker command is configured, but no
   broker was running, so Celery execution paths were not exercised; inline mode was.
5. **Load and soak behaviour.** Only sequential latency was measured. No concurrency, throughput or memory-growth
   measurement was taken.
6. **Browser coverage.** Manual checks covered the five screens above at 1440×900. Other screens (networking, storage,
   audit, members, API keys, health, reconciliation, organization, quotas, configurations) were not individually
   exercised in the browser. No responsive or accessibility audit was performed.
7. **Tracing.** OTLP export is implemented but no collector was running, so trace export was not verified end-to-end.

## 5. Claims explicitly **not** made

- No claim that this runs on real virtual machines. The default provider is a simulator that stores simulated state in
  `simulated_instances`.
- No claim of production scale. The measured numbers are single-process, in-process ASGI, SQLite.
- No claim that the Proxmox integration works against a cluster.
- No claim that the Docker stack has been validated end-to-end.
- No claim of a security audit. `SECURITY.md` lists known gaps rather than asserting completeness.

## 6. Repository hygiene

- `.env` is git-ignored; `.env.example` contains placeholders only.
- No secrets, tokens or credentials exist in the tree; the seeded demo passwords are development fixtures documented in
  the README.
- Scratch databases (`demo.db`, `mig.db`, `ci.db`, `nexus.db`) are removed or ignored.
- `LICENSE` retains the inherited MIT copyright; `NOTICE` separates inherited from new work; `docs/AUDIT_INHERITED_CODEBASE.md`
  records the audit.
- Generated artefacts intentionally **not** committed: `node_modules/`, `frontend/dist/`, `.venv/`, `__pycache__/`.
