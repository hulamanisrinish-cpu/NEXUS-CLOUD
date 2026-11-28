import { useEffect, useState } from "react";
import { Building2, Check, Plus, Users } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { DashboardSummary, Member, Organization, Quota } from "../types";
import { ErrorBox, Field, Notice, PageHeader, Panel, Progress, Stat } from "../components/ui";

export default function OrganizationPage() {
  const { activeOrganization, organizations, me, can, refresh, selectOrganization } = useAuth();
  const orgId = activeOrganization?.id;
  const quota = useApi<Quota>(orgId ? `/quotas` : null);
  const members = useApi<Member[]>(orgId ? `/organizations/${orgId}/members` : null);
  const summary = useApi<DashboardSummary>(orgId ? "/dashboard/summary" : null);
  const [name, setName] = useState(activeOrganization?.name ?? "");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [newOrg, setNewOrg] = useState({ name: "", slug: "" });

  useEffect(() => {
    setName(activeOrganization?.name ?? "");
  }, [activeOrganization?.id, activeOrganization?.name]);

  const save = async () => {
    if (!orgId) return;
    setError(null);
    setMessage(null);
    try {
      await api<Organization>(`/organizations/${orgId}`, { method: "PATCH", body: { name } });
      await refresh();
      setMessage("Organization updated");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  };

  const createOrg = async () => {
    setError(null);
    try {
      const created = await api<Organization>("/organizations", {
        method: "POST",
        body: { name: newOrg.name, slug: newOrg.slug || undefined },
        skipOrg: true,
      });
      setCreateOpen(false);
      setNewOrg({ name: "", slug: "" });
      await refresh();
      selectOrganization(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create organization");
    }
  };

  return (
    <div>
      <PageHeader
        title="Organization"
        description="Tenant boundary for every resource, quota, member, API key and audit record."
        actions={
          <button className="btn-secondary" onClick={() => setCreateOpen((open) => !open)}>
            <Plus className="h-4 w-4" /> New organization
          </button>
        }
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && (
        <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>
      )}

      {createOpen && (
        <Panel title="Create organization" className="mb-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Name">
              <input className="input" value={newOrg.name} onChange={(e) => setNewOrg({ ...newOrg, name: e.target.value })} />
            </Field>
            <Field label="Slug" hint="Optional; derived from the name.">
              <input className="input" value={newOrg.slug} onChange={(e) => setNewOrg({ ...newOrg, slug: e.target.value })} />
            </Field>
            <div className="flex items-end">
              <button className="btn-primary w-full" disabled={newOrg.name.length < 2} onClick={createOrg}>
                <Check className="h-4 w-4" /> Create & switch
              </button>
            </div>
          </div>
        </Panel>
      )}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Organization" value={activeOrganization?.name ?? "—"} hint={activeOrganization ? `slug: ${activeOrganization.slug}` : undefined} />
        <Stat label="Members" value={members.data?.length ?? "—"} hint="Users with an organization role" />
        <Stat label="Virtual machines" value={summary.data ? Object.values(summary.data.vms).reduce((a, b) => a + b, 0) : "—"} hint="Excluding soft-deleted" />
        <Stat label="Your role" value={(me?.role ?? "—").replace(/_/g, " ")} hint={`${me?.permissions.length ?? 0} effective permissions`} />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Panel title="Organization settings" className="lg:col-span-2">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Display name">
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} disabled={!can("org:manage")} />
            </Field>
            <Field label="Slug">
              <input className="input mono" value={activeOrganization?.slug ?? ""} disabled />
            </Field>
            <Field label="Created">
              <input className="input" value={formatDate(activeOrganization?.created_at)} disabled />
            </Field>
            <Field label="Status">
              <input className="input" value={activeOrganization?.is_active ? "active" : "inactive"} disabled />
            </Field>
          </div>
          {can("org:manage") && (
            <div className="mt-4">
              <button className="btn-primary" onClick={save}>Save changes</button>
            </div>
          )}
        </Panel>

        <Panel title="Plan limits" subtitle="Quota enforced on every allocation">
          {quota.data ? (
            <div className="space-y-3">
              <Progress label="Virtual machines" value={quota.data.used_vms} max={quota.data.max_vms} compact />
              <Progress label="vCPU" value={quota.data.used_vcpu} max={quota.data.max_vcpu} compact />
              <Progress label="Memory (MB)" value={quota.data.used_memory_mb} max={quota.data.max_memory_mb} compact />
              <Progress label="Storage (GB)" value={quota.data.used_storage_gb} max={quota.data.max_storage_gb} compact />
              <Progress label="Public IPs" value={quota.data.used_public_ips} max={quota.data.max_public_ips} compact />
            </div>
          ) : (
            <p className="text-xs text-slate-500">Loading quota…</p>
          )}
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Members" actions={<span className="flex items-center gap-1 text-[11px] text-slate-500"><Users className="h-3 w-3" />{members.data?.length ?? 0}</span>} bodyClassName="p-0">
          <ul className="divide-y divide-surface-800/70">
            {(members.data ?? []).slice(0, 6).map((member) => (
              <li key={member.id} className="flex items-center justify-between px-4 py-2.5">
                <div>
                  <p className="text-sm text-slate-200">{member.full_name || member.email}</p>
                  <p className="text-[11px] text-slate-500">{member.email}</p>
                </div>
                <span className="mono text-[11px] text-slate-400">{member.role}</span>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title="Your organizations" bodyClassName="p-0">
          <ul className="divide-y divide-surface-800/70">
            {organizations.map((org) => (
              <li key={org.id} className="flex items-center justify-between px-4 py-2.5">
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-nexus-300" />
                  <div>
                    <p className="text-sm text-slate-200">{org.name}</p>
                    <p className="mono text-[11px] text-slate-500">{org.slug}</p>
                  </div>
                </div>
                <span className="text-[11px] text-slate-500">{org.id === activeOrganization?.id ? "active" : ""}</span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      <div className="mt-4">
        <Notice>
          Super administrators can read across tenants by selecting an organization; tenant roles are always limited to
          the organization in the <span className="mono">X-Organization-Id</span> header.
        </Notice>
      </div>
    </div>
  );
}
