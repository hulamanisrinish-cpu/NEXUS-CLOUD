# Changelog

All notable changes to NEXUS CLOUD. This project started as a rebuild of an MIT-licensed FastAPI management API; the
initial public release is the point at which the domain was replaced.

## [1.0.0] — 2026-11-28

### Added

**Tenancy and identity**
- Organizations, memberships, five roles with explicit permission catalogues.
- Argon2id password hashing; JWT access tokens with `iss`/`aud`/`jti`; rotating refresh tokens with reuse detection.
- Session listing and revocation; optional Redis-backed revocation and rate limiting.
- Organization API keys with scopes, expiry, prefix lookup and hashed secrets.

**Infrastructure domain**
- Compute nodes with reserved/free capacity accounting and heartbeat timestamps.
- Virtual machines with a validated lifecycle state machine and transition history.
- Four scheduler strategies with weighted scoring, hard constraints and anti-affinity.
- Quotas for VMs, vCPU, memory, storage, public IPs and active jobs, enforced by conditional updates.
- Networks, CIDR-validated subnets, IPAM allocations and security-group metadata.
- Volumes with quota reservation, attach/detach, snapshot metadata.

**Provisioning**
- Durable job queue with compare-and-set claiming, attempt history, exponential backoff, timeouts and cancellation.
- Idempotent request handling and deterministic provider idempotency keys.
- Transactional outbox for events.
- Inline worker and Celery worker/beat runtimes.
- Provider protocol with mock provider (simulated state) and Proxmox VE adapter.

**Operations**
- Reconciliation runs, issue tracking and conservative auto-heal.
- Prometheus metrics, structured JSON logging, request/trace correlation, health and readiness probes.
- React + TypeScript console with 17 screens.
- Docker Compose stack: PostgreSQL, Redis, RabbitMQ, API, workers, console, Prometheus, Grafana.
- 79 automated tests; ruff, mypy, bandit and pip-audit in CI on SQLite and PostgreSQL.

### Changed from the inherited template
- Replaced the generic user/CRUD domain with the multi-tenant orchestration domain.
- Replaced synchronous request-time work with a durable job pipeline.
- Replaced ad-hoc error responses with a single error envelope including a request id.
- Removed inherited modules that no longer had a caller; see `docs/AUDIT_INHERITED_CODEBASE.md`.

### Known limitations
- The Proxmox adapter is unit-tested against mocked HTTP only; no live cluster verification.
- The mock provider simulates state; it is not a virtualization backend.
- Single-region control plane; no cross-region replication or leader election.
- No billing, no image registry, no SSH key management beyond per-request validation.
