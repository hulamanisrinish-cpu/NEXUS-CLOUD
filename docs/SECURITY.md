# Security

## 1. Threat model

Assets, in order of impact if compromised:

1. **Tenant isolation** — one customer reading or mutating another's machines, volumes or audit data.
2. **Credentials** — passwords, refresh tokens, API keys, provider tokens.
3. **Infrastructure integrity** — deleting or resizing machines without authorization; exhausting shared capacity.
4. **Auditability** — an attacker performing actions that leave no trace.

Out of scope for this implementation: host-level compromise of the API container, supply-chain compromise of the Python
or npm ecosystem, physical access to the database, and DDoS beyond basic rate limiting.

## 2. Authentication

| Mechanism | Details |
| --- | --- |
| Password hashing | Argon2id via `pwdlib`/`argon2-cffi`; no plaintext or reversible storage |
| Access token | JWT, HS256, 15-minute default lifetime, claims `sub`, `org`, `role`, `jti`, `iss`, `aud`, `exp`, `iat` |
| Refresh token | Opaque random value, stored hashed, single use; rotation issues a new token and records `replaced_by` |
| Reuse detection | Presenting a rotated token revokes the whole session family |
| Revocation | Per-session (`revoked_at`) plus optional Redis denylist for immediate access-token invalidation |
| API keys | `nexus_<prefix>_<secret>` format; only `prefix` and `hashed_key` are stored; scopes intersect with the owner's permissions |
| Password reset | Single-use hashed token with 30-minute expiry; the token is only returned in the response when `EXPOSE_RESET_TOKEN=true` (test/development) |

JWT validation enforces issuer and audience, so a token minted for another service is rejected even with a shared secret.

## 3. Authorization

Three independent gates:

1. **Tenant resolution.** `X-Organization-Id` must correspond to a membership of the caller. Platform administrators
   may select any organization. A missing or foreign organization id is `403`/`404`, never silently defaulted.
2. **Permission keys.** Roles map to permissions such as `vm:create`, `vm:power`, `vm:delete`, `quota:manage`,
   `member:manage`, `apikey:manage`, `network:manage`, `volume:manage`, `audit:read`, `reconcile:run`.
3. **Object ownership.** Services scope queries by `organization_id`. Cross-tenant identifiers return `404` to avoid
   confirming existence.

The effective permission set for a request is the intersection of the key's scopes (if an API key was used) and the
owner's role permissions. There is no tenant-settable `super_admin`.

## 4. Tenant isolation evidence

| Control | Where | Test |
| --- | --- | --- |
| Listing filters by organization | `services/vms.py`, `services/networking.py`, `services/storage.py` | `test_tenancy.py` |
| Cross-tenant read is 404 | endpoint dependencies + service lookups | `test_tenancy.py` |
| Cross-tenant mutation rejected | same | `test_tenancy.py` |
| Volume attach across tenants rejected | `services/storage.py` | `test_tenancy.py` |
| API key bound to its organization | `services/auth.py` | `test_auth.py` |
| Audit rows carry organization | `services/audit.py` | `test_tenancy.py` |

## 5. Transport and headers

- CORS is an explicit allowlist (`CORS_ORIGINS`); credentials are disabled because the console uses bearer tokens.
- `X-Forwarded-For` is only trusted from configured proxies (`TRUSTED_PROXIES`), so client IPs in audit logs cannot be
  spoofed by arbitrary callers.
- Security headers for the console are set in `frontend/nginx.conf` (`X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`). A strict CSP is **not** configured; see gaps below.
- Errors never include stack traces or SQL; they carry a code, a message, optional details and the request id.

## 6. Rate limiting and abuse

- Authentication endpoints have a stricter limit (`AUTH_RATE_LIMIT_PER_MINUTE`, default 10/min) than the general API
  (default 240/min).
- With Redis configured the limiter is distributed; without Redis it is per-process, which is documented rather than
  pretended otherwise.
- `nexus_rate_limited_requests_total{scope}` exposes limiter activity.

## 7. Secrets

- `SECRET_KEY` has **no default in production**: startup fails if it is unset when `ENVIRONMENT=production`.
- Provider credentials (Proxmox token id/secret) come from environment variables only and are never logged or returned
  by any endpoint.
- `/metrics` can require a bearer token (`METRICS_TOKEN`).
- `.env` is git-ignored; `.env.example` contains placeholders only.

## 8. Audit trail

- Tenant-relevant mutations write an `audit_events` row **in the same transaction** as the change, so a rolled-back
  action leaves no audit row and a committed action cannot be missing one.
- Fields: actor, organization, action, resource type/id, outcome, IP, request id, structured details.
- Login failures, permission denials and quota rejections are recorded with `outcome` `failure`/`denied`.
- Audit rows are append-only through the API; there is no update or delete endpoint.

## 9. Dependencies and static analysis

CI runs `ruff`, `mypy`, `bandit` (application code) and `pip-audit`. `pip-audit` failures are reported but do not fail the
build in this configuration; treat its output as a task list rather than a guarantee.

## 10. Known gaps

Stated plainly, because a security document that claims completeness is a liability:

1. **No CSP or HSTS** on the console; deploy behind a reverse proxy that adds them.
2. **No MFA/TOTP**, no WebAuthn, no SSO/SAML/OIDC federation.
3. **No field-level encryption** for SSH public keys or metadata.
4. **No secret rotation flow** for provider credentials; they are changed by redeploying with new environment values.
5. **Rate limiting is approximate** (fixed window) and per-process without Redis.
6. **No automated dependency update bot**; Renovate/Dependabot is not configured.
7. **Audit retention and tamper-evidence** (hash chaining, external shipping) are not implemented.
8. **Proxmox adapter** has not been exercised against a real cluster, so its TLS and token handling are verified only by
   unit tests with mocked HTTP.
