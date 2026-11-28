# Testing

## 1. Strategy

The suite tests the API through HTTP (HTTPX `ASGITransport`) against a real database and the real service layer. Only
the outside world is simulated: the provider is the mock adapter, and time-sensitive retry delays are configured to zero.
That means a passing test exercises routing, dependencies, permissions, transactions and serialization — the same code
that runs in production.

What is deliberately *not* mocked: SQLAlchemy sessions, quota maths, the scheduler, the state machine, the job claim.

## 2. Running

```bash
pytest -q                       # all tests
pytest tests/test_scheduler.py -q
pytest -q -k "concurrent"       # concurrency tests only
```

Environment is prepared in `tests/conftest.py` **before** the app is imported:

```
ENVIRONMENT=test
SECRET_KEY=test-secret
LOG_JSON=false
EXPOSE_RESET_TOKEN=true
PROVISIONING_RETRY_BASE_SECONDS=0
PROVIDER=mock
DATABASE_URL=sqlite+aiosqlite:///<tmp>/test.db
```

A file-based SQLite database (not `:memory:`) is used so multiple async connections see the same schema.

## 3. Modules

| Module | Focus |
| --- | --- |
| `test_auth.py` | registration, login, refresh rotation, reuse detection, logout, password change/reset, API keys |
| `test_tenancy.py` | organization scoping, cross-tenant reads/mutations rejected, member management |
| `test_rbac.py` | permission enforcement per role, API-key scope intersection |
| `test_vm_lifecycle.py` | legal/illegal transitions, power actions, resize rules, transition history |
| `test_quota.py` | limit enforcement, concurrent reservations, release correctness, quota updates |
| `test_scheduler.py` | four strategies, filters, anti-affinity, oversubscription, preview purity |
| `test_provisioning.py` | claim/retry/failure paths, idempotent provider calls, cancellation, lease reclaim |
| `test_idempotency.py` | replay returns stored response, conflicting payload rejected |
| `test_networking.py` | CIDR validation, subnet containment, IPAM conflicts, public IP quota |
| `test_reconciliation.py` | drift detection, issue lifecycle, dry-run behaviour, reservation reclaim |
| `test_providers.py` | provider protocol conformance, mock determinism, Proxmox request construction against mocked HTTP |
| `test_health.py` | liveness, readiness, dependencies, metrics exposition |
| `test_migrations.py` | migration applies and downgrades from an empty database |

## 4. Concurrency tests

Two properties matter most, and both are tested with genuinely concurrent writers rather than sequential calls:

- **Quota cannot be oversubscribed.** N concurrent creates against a limit that fits fewer than N succeed exactly
  `limit // request` times; every other request returns `quota_exceeded`, and the final `used_*` equals the successful
  total.
- **Capacity reservation is atomic.** N concurrent placements against a node with room for fewer succeed only up to
  capacity; reservations never exceed the node's total after any interleaving.

These tests pass on SQLite (write lock) and are written to also hold on PostgreSQL (row locks), which CI verifies by
running the suite against both.

## 5. Provider tests

`test_providers.py` verifies:

- the mock provider is deterministic for the same idempotency key,
- configured failure rate produces retryable errors (with `MOCK_PROVIDER_FAIL_RATE=1.0`),
- the Proxmox adapter builds the expected requests (method, path, auth header, body) against a mocked transport, including
  "already exists" handling and TLS-verification configuration.

**Limitation, stated plainly:** no test contacts a real Proxmox host. Request construction and response parsing are
covered; live cluster behaviour (permissions, storage names, task polling) is not.

## 6. Static analysis

| Tool | Command | Scope |
| --- | --- | --- |
| Ruff lint | `ruff check app tests` | correctness and style rules |
| Ruff format | `ruff format --check app tests` | formatting |
| Mypy | `mypy app` | type checking of 65 modules |
| Bandit | `bandit -q -r app -x tests` | security patterns |
| pip-audit | `pip-audit --skip-editable` | dependency advisories |

## 7. Frontend checks

`cd frontend && npm run build` runs `tsc -b` (strict TypeScript) followed by a Vite production build. There is **no**
frontend unit test suite and no browser E2E suite; UI verification was manual, which the verification report states
explicitly.

## 8. What the suite does not cover

- PostgreSQL-specific SQL plans and index usage (functionally covered, not performance-tested).
- Multi-process behaviour (multiple uvicorn workers, multiple Celery workers over a real broker).
- Load, soak and chaos testing.
- Real infrastructure provisioning.
- Browser rendering, accessibility and responsive layout.
