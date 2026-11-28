# Database design

PostgreSQL 16 is the reference database. SQLite (`aiosqlite`) is supported for development and the test suite, and the
schema avoids PostgreSQL-only types so both accept the same migrations.

## 1. Tables

### Identity and tenancy

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `users` | Platform identities | unique `email`; `hashed_password` (Argon2id); `is_active`, `is_superuser` |
| `organizations` | Tenants | unique `slug`; `is_active` |
| `roles` | Role definitions, seeded | unique `key` |
| `permissions` | Permission catalogue, seeded | unique `key` |
| `role_permissions` | Role → permission | composite PK `(role_id, permission_id)` |
| `memberships` | User ↔ organization ↔ role | unique `(user_id, organization_id)` |
| `refresh_tokens` | Rotating refresh sessions | unique `token_hash`; `revoked_at`, `replaced_by`, `expires_at` |
| `api_keys` | Machine credentials | unique `prefix`; stores `hashed_key`, never plaintext |
| `password_reset_tokens` | Single-use reset tokens | unique `token_hash`; `used_at` |

### Infrastructure

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `compute_nodes` | Schedulable capacity | `total_*`, `reserved_*`; `status`, `is_schedulable`; unique `name` |
| `virtual_machines` | Desired state | unique `(organization_id, name)`; `status` enum; `node_id` FK |
| `lifecycle_transitions` | Immutable audit of state changes | `from_status`, `to_status`, `reason`, `error_detail` |
| `resource_reservations` | Time-bounded capacity holds | `state` enum, `expires_at` |
| `quotas` | Per-organization limits and usage | one row per organization, `used_*` counters |
| `provisioning_jobs` | Durable work queue | `status`, `attempts`, `max_attempts`, `available_at` |
| `job_attempts` | Attempt history | `(job_id, attempt_no)` unique |
| `outbox_events` | Transactional event publication | `published_at` nullable |
| `idempotency_records` | Request replay protection | unique `(organization_id, key)`; stores request hash + response |
| `audit_events` | Append-only tenant audit | indexed by `(organization_id, created_at)` |
| `system_settings` | Runtime platform flags | key/value |

### Networking and storage

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `networks` | Tenant virtual networks | unique `(organization_id, name)`; `cidr` |
| `subnets` | Subdivisions of a network | unique `(network_id, cidr)`; `gateway` |
| `ip_allocations` | Address assignments | unique `(subnet_id, ip_address)` |
| `security_groups` | Firewall rule metadata | unique `(organization_id, name)`; JSONB-ish `rules` |
| `volumes` | Block storage | unique `(organization_id, name)`; `attached_vm_id` |
| `snapshots` | Volume snapshot metadata | `volume_id` FK |

### Reconciliation

| Table | Purpose |
| --- | --- |
| `reconciliation_runs` | One row per run: counts, status, timing |
| `reconciliation_issues` | Detected discrepancies, severity, resolution |
| `simulated_instances` | The mock provider's "external world" — observed state |

## 2. Invariants

These are the rules the schema and services jointly protect. Each is covered by at least one test.

1. **Quota never exceeds its limit.** `used_* <= max_*` after any transaction. Enforced by conditional `UPDATE`:
   ```sql
   UPDATE quotas
      SET used_vcpu = used_vcpu + :n
    WHERE organization_id = :org
      AND used_vcpu + :n <= max_vcpu;
   ```
   `rowcount == 0` means "reject", not "retry in Python".

2. **Node reservations never exceed capacity.**
   ```sql
   UPDATE compute_nodes
      SET reserved_vcpu = reserved_vcpu + :n
    WHERE id = :node
      AND total_vcpu * :overcommit >= reserved_vcpu + :n;
   ```

3. **Reservations are released exactly once.** Release is a clamped decrement (`GREATEST(used - n, 0)`), so a duplicate
   release cannot drive a counter negative.

4. **A VM has one active job per operation type.** Enforced in the provisioning service, not by a unique index, because
   historical jobs are retained for audit.

5. **Lifecycle transitions are monotonic.** The state machine in `app/services/lifecycle.py` defines the allowed graph;
   illegal transitions raise before any write occurs.

6. **Job ownership is exclusive.** Claiming requires `status='queued'` and sets `worker_id`; a job whose worker heartbeat
   has expired is eligible for reclaim after `PROVISIONING_JOB_TIMEOUT_SECONDS`.

7. **Tenant isolation.** Every tenant table carries `organization_id`; service queries always filter on it.

## 3. Indexes

Chosen for the access paths the product actually uses:

| Index | Supports |
| --- | --- |
| `ix_virtual_machines_org_status` | console listing, dashboard counts |
| `ix_provisioning_jobs_status_available` | worker polling (`status='queued' AND available_at <= now`) |
| `ix_audit_events_org_created` | audit screen ordered by recency |
| `ix_ip_allocations_subnet` | next-free-address scan |
| `ix_outbox_events_unpublished` (partial-ish predicate on nullable column) | publisher loop |
| `ix_reconciliation_issues_resolved` | open-issue counter and list |

## 4. Enum handling

Enums are stored as strings (`SAEnum(..., native_enum=False)`) so SQLite and PostgreSQL behave identically and migrations
do not need `ALTER TYPE` for new values. Values are validated in Pydantic as well.

## 5. Migrations

- Initial revision: `alembic/versions/71686a7d67ef_initial_nexus_cloud_schema.py`.
- `alembic upgrade head` must work from an empty database; CI applies and then rolls back to `base`.
- `AUTO_CREATE_SCHEMA=true` exists for local SQLite convenience only; production runs migrations in a dedicated
  container before the API starts.
- Downgrades are implemented for the initial revision so a failed rollout is reversible.

## 6. Size and growth notes

- `job_attempts`, `audit_events`, `lifecycle_transitions` and `outbox_events` are append-only and grow with activity.
  A retention job is **not** implemented; see [ROADMAP](ROADMAP.md).
- `simulated_instances` exists only for the mock provider and can be dropped in a real deployment.
- Counters (`reserved_*`, `used_*`) are denormalised for atomic enforcement. Reconciliation recomputes them and reports
  drift, which is the safety net for the denormalisation.
