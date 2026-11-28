# Audit of the inherited codebase

## 1. What was inherited

The repository began as `fastapi-management-api` (MedinDev), an MIT-licensed FastAPI project. Before any change, the
existing tree was read and classified.

| Area | Inherited state | Verdict |
| --- | --- | --- |
| Licence | MIT, copyright MedinDev | **Retained unchanged** in `LICENSE` |
| Application layout | `app/` package with `api/`, `core/`, `models/`, `schemas/`, `services/` | Kept as a convention; contents rebuilt |
| Auth | JWT access/refresh, Argon2 hashing | Kept as a pattern; reimplemented with `iss`/`aud`/`jti`, rotation and reuse detection |
| Database | SQLAlchemy + Alembic, synchronous sessions | Replaced with async SQLAlchemy 2.0 and a single initial migration |
| Docker | `docker/Dockerfile`, `Dockerfile.prod`, Compose files | Replaced with one multi-stage non-root image and one Compose stack |
| Docs | Placeholder/absent `docs/` | Written from scratch |
| Tests | Template tests tied to the old domain | Replaced entirely |
| Frontend | None | New React + TypeScript console |
| `.env.example` | Boilerplate for the old settings | Rewritten for the actual settings object |

No original source file from the template's domain layer survived unchanged: the entities (users/items/CRUD) do not
exist in this product. The inherited value is architectural convention plus the licence, both acknowledged.

## 2. Preserved deliberately

1. **MIT licence and copyright line.** The notice must remain for the inherited portions.
2. **FastAPI + SQLAlchemy + Alembic + Docker composition.** Familiar to anyone who knew the original project, and
   appropriate for the workload.
3. **Layered `app/` structure.** Extended with `providers/` and `worker/` rather than restructured.
4. **Argon2 password hashing.** Correct choice in the original; kept.
5. **Environment-driven configuration.** Extended into a typed `Settings` object with production validation.

## 3. Removed

| Removed | Why |
| --- | --- |
| Generic item/CRUD modules | Not part of an infrastructure control plane |
| Synchronous DB access in request handlers | The workload is I/O bound; async end to end |
| Ad-hoc error responses | Replaced by a single error envelope with a request id |
| Duplicate Dockerfiles (`Dockerfile.prod`) | One image, different entrypoints |
| Template-specific tests | They asserted behaviour that no longer exists |
| `pytest.ini` | Pytest configuration lives in `pyproject.toml` |
| Helper patch script (`scripts/_patch_types.py`) | Development scratch file, not project code |

Nothing was removed to hide a failing test; each removal is a consequence of the domain change.

## 4. Gaps found in the inherited project

These were the reasons the domain layer could not simply be extended:

1. **No tenancy.** Queries were global. Retrofitting `organization_id` into every read path is a rewrite, not a patch.
2. **No concurrency control.** Read-modify-write updates cannot enforce quotas or capacity under load.
3. **No durable work.** Everything happened inside the request; a crash lost the operation silently.
4. **No state machine.** Status was a free-form string with no transition validation.
5. **No idempotency.** A client retry created duplicates.
6. **No observability.** No metrics, no correlation ids, no readiness semantics.
7. **No provider abstraction.** Nothing separated the API from the thing that actually creates machines.

Each gap maps to a document in `docs/` and to tests in `tests/`.

## 5. Attribution practice

- `LICENSE` is untouched.
- `NOTICE` states what is inherited and what is new.
- `README.md` links to this audit rather than implying the whole repository is original work.
- `CHANGELOG.md` records the break from the inherited domain explicitly.
