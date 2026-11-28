# API reference

Base path: `/api/v1` · Interactive schema: `/docs` (Swagger UI) and `/redoc` · OpenAPI JSON:
`/api/v1/openapi.json`.

## Conventions

| Concern | Convention |
| --- | --- |
| Auth | `Authorization: Bearer <access_token>` or `X-API-Key: nexus_…` |
| Tenant | `X-Organization-Id: <id>` required for tenant-scoped endpoints |
| Idempotency | `Idempotency-Key: <opaque string>` on `POST /vms` and other infrastructure mutations |
| Correlation | `X-Request-ID` accepted and echoed; generated when absent |
| Pagination | `?page=1&page_size=20` (max 100) → `{items, meta:{page,page_size,total,pages,has_next,has_prev}}` |
| Errors | `{ "error": { "code", "message", "details", "request_id" } }` |
| Time | ISO-8601 UTC |

### Error codes

`unauthorized`, `forbidden`, `not_found`, `validation_error`, `conflict`, `quota_exceeded`, `capacity_unavailable`,
`invalid_transition`, `rate_limited`, `idempotency_conflict`, `provider_error`, `internal_error`.

---

## Authentication — `/auth`

| Method | Path | Description |
| --- | --- | --- |
| POST | `/auth/register` | Create a user (optionally with a first organization) |
| POST | `/auth/login` | Email + password → access token, refresh token, user, memberships |
| POST | `/auth/refresh` | Rotate refresh token; reuse revokes the session family |
| POST | `/auth/logout` | Revoke the presented refresh token |
| GET | `/auth/me` | Current user, memberships, active organization, role, permissions |
| PATCH | `/auth/me` | Update profile (full name, password with current-password check) |
| POST | `/auth/password` | Change password |
| POST | `/auth/password-reset/request` | Request a reset token |
| POST | `/auth/password-reset/confirm` | Consume the reset token and set a new password |
| GET | `/auth/sessions` | List active refresh sessions |
| DELETE | `/auth/sessions` | Revoke all sessions except the current one |
| GET | `/auth/access-token-ttl` | Remaining lifetime of the presented access token |

```bash
curl -s localhost:8000/api/v1/auth/login -H 'content-type: application/json' \
  -d '{"email":"owner@acme.dev","password":"NexusDemo123!"}'
```

```json
{
  "access_token": "eyJ…",
  "refresh_token": "…",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {"id": 1, "email": "owner@acme.dev", "is_superuser": false, "…": "…"},
  "memberships": [{"organization_id": 1, "organization_name": "Acme Cloud", "role": "org_owner", "permissions": ["…"]}]
}
```

---

## Organizations — `/organizations`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/organizations` | authenticated | Organizations the caller belongs to |
| POST | `/organizations` | authenticated | Create an organization; caller becomes `org_owner` |
| GET | `/organizations/{org_id}` | `org:read` | Organization detail |
| PATCH | `/organizations/{org_id}` | `org:manage` | Rename |
| GET | `/organizations/{org_id}/members` | `member:read` | Members with role |
| POST | `/organizations/{org_id}/members` | `member:manage` | Add an existing user by email with a role |
| PATCH | `/organizations/{org_id}/members/{membership_id}` | `member:manage` | Change role |
| DELETE | `/organizations/{org_id}/members/{membership_id}` | `member:manage` | Remove member (last owner protected) |
| GET | `/organizations/{org_id}/roles` | `member:read` | Role catalogue with permissions |
| GET | `/organizations/permissions/catalogue` | authenticated | Full permission catalogue |
| GET | `/organizations/{org_id}/api-keys` | `apikey:read` | List keys (never secrets) |
| POST | `/organizations/{org_id}/api-keys` | `apikey:manage` | Create key; plaintext returned once |
| DELETE | `/organizations/{org_id}/api-keys/{key_id}` | `apikey:manage` | Revoke |

---

## Virtual machines — `/vms`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/vms` | `vm:read` | List with `status`, `search`, pagination |
| POST | `/vms` | `vm:create` | Create 1–10 machines; reserves quota and capacity, enqueues jobs |
| GET | `/vms/{vm_id}` | `vm:read` | Detail |
| PATCH | `/vms/{vm_id}` | `vm:update` | Resize/tags/metadata (stopped or failed only; quota adjusted) |
| DELETE | `/vms/{vm_id}` | `vm:delete` | Soft delete; enqueues deletion job |
| POST | `/vms/{vm_id}/actions/{action}` | `vm:power` | `start`, `stop`, `restart` |
| GET | `/vms/{vm_id}/activity` | `vm:read` | Lifecycle transition history |

Create request:

```json
{
  "name": "web-01",
  "hostname": "web-01.acme.internal",
  "vcpu": 2,
  "memory_mb": 2048,
  "disk_gb": 40,
  "image": "ubuntu-24.04",
  "region": "eu-central",
  "availability_zone": "az-1",
  "ssh_public_key": "ssh-ed25519 AAAAC3Nz… user@host",
  "tags": ["web", "prod"],
  "metadata": {"team": "platform"},
  "count": 1
}
```

Validation worth knowing: names are lowercase alphanumeric with hyphens; `memory_mb` must be a multiple of 256; images
are drawn from a fixed set; regions from `eu-central|us-east|us-west|ap-south`; AZ from `az-1..3`; SSH keys must be
OpenSSH public keys; at most 20 tags and 50 scalar metadata entries.

Response `201`:

```json
{"virtual_machines": [{"id": 12, "name": "web-01", "status": "queued", "…": "…"}],
 "jobs": [34], "idempotent_replay": false}
```

Statuses: `requested`, `queued`, `provisioning`, `running`, `stopping`, `stopped`, `restarting`, `failed`, `deleting`,
`deleted`.

---

## Compute nodes — `/compute-nodes`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/compute-nodes` | `node:read` | Inventory with derived `free_*` and `utilization` |
| POST | `/compute-nodes` | platform admin | Register capacity |
| GET | `/compute-nodes/{node_id}` | `node:read` | Detail |
| PATCH | `/compute-nodes/{node_id}` | platform admin | Status (`online`/`maintenance`/`offline`), schedulability, totals |

---

## Quotas — `/quotas`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/quotas` | `quota:read` | Limits and usage for the active organization |
| PUT | `/quotas` | `quota:manage` | Update limits (validated so usage ≤ limit is preserved) |
| GET | `/quotas/usage` | `quota:read` | Per-resource utilisation list for charts |

---

## Jobs — `/jobs`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/jobs` | `job:read` | Filter by `status`; newest first |
| GET | `/jobs/summary` | `job:read` | Counts by status |
| GET | `/jobs/{job_id}` | `job:read` | Detail plus attempt history |
| POST | `/jobs/{job_id}/cancel` | `job:cancel` | Cancel a queued job |

---

## Networks — `/networks`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/networks` | `network:read` | List |
| POST | `/networks` | `network:manage` | Create with CIDR validation |
| GET | `/networks/{network_id}` | `network:read` | Detail |
| GET | `/networks/{network_id}/subnets` | `network:read` | Subnets |
| POST | `/networks/{network_id}/subnets` | `network:manage` | Create subnet (must fit the parent CIDR) |
| GET | `/networks/ip-allocations/all` | `network:read` | Allocations for the organization |
| POST | `/networks/ip-allocations` | `network:manage` | Allocate next free address (`kind`: `private`/`public`) |
| DELETE | `/networks/ip-allocations/{allocation_id}` | `network:manage` | Release |
| GET | `/networks/security-groups/all` | `network:read` | Security groups with rules |
| POST | `/networks/security-groups` | `network:manage` | Create with validated rules |

---

## Volumes — `/volumes`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/volumes` | `volume:read` | List |
| POST | `/volumes` | `volume:manage` | Create; reserves storage quota |
| GET | `/volumes/{volume_id}` | `volume:read` | Detail |
| POST | `/volumes/{volume_id}/attach` | `volume:manage` | Attach to a VM in the same organization |
| POST | `/volumes/{volume_id}/detach` | `volume:manage` | Detach |
| DELETE | `/volumes/{volume_id}` | `volume:manage` | Delete; releases quota |
| GET | `/volumes/{volume_id}/snapshots` | `volume:read` | Snapshot metadata |
| POST | `/volumes/{volume_id}/snapshots` | `volume:manage` | Record a snapshot |

---

## Scheduler — `/scheduler`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| POST | `/scheduler/preview` | `vm:create` | Evaluate a placement request with all four strategies; reserves nothing |

Response: `{request, decisions[] with candidates, recommendation}`. `latency_ms` is scheduler execution time only.

---

## Reconciliation — `/reconciliation`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| POST | `/reconciliation/run` | `reconcile:run` | Run now (`{"dry_run": true}` to skip repair) |
| GET | `/reconciliation/runs` | `reconcile:read` | Paginated runs |
| GET | `/reconciliation/runs/{run_id}` | `reconcile:read` | Run detail with issues |
| GET | `/reconciliation/issues` | `reconcile:read` | Filter by `resolved`, `kind`, `severity` |
| POST | `/reconciliation/issues/{issue_id}/resolve` | `reconcile:run` | Acknowledge without altering infrastructure |

---

## Audit — `/audit-events`

| Method | Path | Permission | Description |
| --- | --- | --- | --- |
| GET | `/audit-events` | `audit:read` | Filters: `action`, `outcome`, `search`, `actor_user_id`, `resource_type`, pagination |
| GET | `/audit-events/actions` | `audit:read` | Distinct action names for filter menus |

---

## Dashboard and health

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/dashboard/summary` | authenticated | VM/job counts, capacity, quota, open issues, recent audit |
| GET | `/api/v1/health` | authenticated | Dependencies: database, provider, provisioning mode |
| GET | `/health` | none | Liveness |
| GET | `/ready` | none | Readiness: database (and Redis when configured) |
| GET | `/metrics` | none/`METRICS_TOKEN` | Prometheus exposition |

---

## Idempotency

`POST /vms` (and other mutating infrastructure endpoints) accept `Idempotency-Key`:

- Same key + same request body → the stored response is returned with `idempotent_replay: true`, and no new resources are
  created.
- Same key + different body → `409 idempotency_conflict`.
- Records are scoped per organization and stored in `idempotency_records` in the same transaction as the mutation.

```bash
curl -s localhost:8000/api/v1/vms \
  -H "authorization: Bearer $TOKEN" -H "X-Organization-Id: 1" \
  -H "Idempotency-Key: 5b1f7c2e" -H 'content-type: application/json' \
  -d '{"name":"api-01","vcpu":2,"memory_mb":2048,"disk_gb":20}'
```
