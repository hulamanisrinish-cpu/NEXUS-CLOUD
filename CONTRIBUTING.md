# Contributing

## Setup

```bash
python -m venv .venv
source .venv/Scripts/activate      # Windows Git Bash; use .venv/bin/activate elsewhere
pip install -e ".[dev]"
cd frontend && npm install
```

Run the API with SQLite for fast iteration:

```bash
DATABASE_URL=sqlite+aiosqlite:///./nexus.db AUTO_CREATE_SCHEMA=true \
  python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Before opening a pull request

```bash
ruff check app tests
ruff format --check app tests
mypy app
pytest -q
cd frontend && npm run build
```

All five must pass. CI additionally runs the suite against PostgreSQL, applies/rolls back migrations, runs `bandit` and
`pip-audit`, and builds both container images.

## Conventions

- **Layering.** Endpoints validate and delegate. Business rules live in `app/services/`. Nothing in `services/` may
  import from `api/`.
- **Tenancy.** Every tenant-owned query filters by `organization_id`. Never trust a client-supplied organization or
  user id for authorization decisions — derive it from the authenticated principal.
- **Concurrency.** Capacity and quota changes must be atomic conditional updates, not read-modify-write in Python.
- **Idempotency.** Any endpoint that mutates infrastructure should accept `Idempotency-Key`; provider calls must be
  idempotent per request key.
- **Errors.** Raise typed errors from `app/core/errors.py`; the middleware renders the standard envelope. Do not return
  ad-hoc dicts with an `error` key.
- **Migrations.** Schema changes ship with an Alembic revision. `alembic upgrade head` must work from an empty database.
- **Docs.** Behaviour changes update the relevant `docs/` page. Claims about performance or external systems must state
  how they were verified.

## Tests

- Put fixtures in `tests/conftest.py`; the suite runs on file-based SQLite through HTTPX ASGI transport.
- Prefer behaviour tests (HTTP status, persisted state) over mocking internals.
- Concurrency tests use `asyncio.gather` over independent sessions and assert that invariants hold — see
  `tests/test_quota_concurrency.py`.
- Do not weaken assertions to make a test pass. If a guarantee changed, change the docs and the test together.

## Commits

Imperative mood, one logical change per commit, body explaining *why*. Do not commit `.env`, databases, `node_modules`
or build output.
