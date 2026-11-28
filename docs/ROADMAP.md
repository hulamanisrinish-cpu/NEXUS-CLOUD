# Roadmap

This file lists what is deliberately missing. A feature is not "planned" unless it appears here; if it is not here and
not in the code, it does not exist.

## 1. Deliberate exclusions from v1.0

| Area | Not implemented | Reason |
| --- | --- | --- |
| Billing and metering | No invoices, pricing, usage export | Requires a product decision, not a code gap |
| Image management | Fixed image allowlist; no upload, no registry sync | Provider-specific; mock has no real images |
| SSH key vault | Keys validated per request, not stored | Avoids claiming a secret-management feature |
| Snapshots | Metadata records only; no provider snapshot call | Honest limitation of the mock provider |
| Multi-region control plane | Single database, single region | Leader election and replication are a separate project |
| Kubernetes manifests | Compose only | Hosting choice left to the operator |
| SSO / SAML / OIDC federation | Local accounts only | Enterprise integration work |
| MFA / WebAuthn | Not implemented | Listed as a security gap |
| Alerting rules | Grafana dashboard only, no rule files | Expressions documented in OBSERVABILITY |
| Log aggregation | stdout only | Platform responsibility |
| Frontend tests | None | Manual verification only; stated in the report |
| Job retry endpoint | Manual SQL documented in FAILURE_RECOVERY | An HTTP retry is easy to get wrong |

## 2. Near-term (next)

1. **Job requeue endpoint** with permission check, quota re-validation and audit entry.
2. **Frontend test baseline** — Vitest for hooks/api client, Playwright for the create-VM flow.
3. **Retention jobs** for `job_attempts`, `audit_events`, `outbox_events`, `lifecycle_transitions`.
4. **Prometheus alert rules** packaged as a file and loaded by Compose.
5. **Real Proxmox verification** in a lab: template cloning, cloud-init, task polling, storage selection.

## 3. Medium-term

1. **Provider plugins**: a second real provider to prove the abstraction is not Proxmox-shaped.
2. **Capacity reservations as first-class UI** — show holds, expiries and who owns them.
3. **Image catalogue** backed by a provider query rather than a constant.
4. **Multi-region placement** with region-level quotas and latency-aware scoring.
5. **Structured cost model** (resource-hours per tenant) derived from lifecycle transitions.

## 4. Longer-term

1. **Split the worker into its own deployable** if job volume outgrows a shared codebase.
2. **Event streaming** replacing the outbox poller (Kafka/NATS), keeping the outbox as the source of truth.
3. **Policy engine** for placement and quota (OPA-style) instead of configuration weights.
4. **Multi-cluster federation** with a placement API above the current scheduler.

## 5. Non-goals

- Becoming a hypervisor. NEXUS CLOUD orchestrates; it does not run VMs itself.
- A general-purpose PaaS. The unit is a machine, not an application.
- Supporting every cloud. The provider interface is intentionally small; breadth is not the goal.
