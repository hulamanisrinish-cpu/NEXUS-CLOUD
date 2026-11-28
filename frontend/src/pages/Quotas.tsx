import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { api } from "../api";
import { useApi } from "../hooks";
import { useAuth } from "../auth";
import type { Quota, QuotaUsage } from "../types";
import { ErrorBox, Field, Notice, PageHeader, Panel, Progress } from "../components/ui";

const FIELDS: Array<{ key: keyof Quota; label: string; hint?: string }> = [
  { key: "max_vms", label: "Max virtual machines" },
  { key: "max_vcpu", label: "Max vCPU cores" },
  { key: "max_memory_mb", label: "Max memory (MB)" },
  { key: "max_storage_gb", label: "Max storage (GB)" },
  { key: "max_public_ips", label: "Max public IPs" },
  { key: "max_active_jobs", label: "Max active jobs" },
];

export default function Quotas() {
  const { can } = useAuth();
  const quota = useApi<Quota>("/quotas", [], 20000);
  const usage = useApi<QuotaUsage[]>("/quotas/usage", [], 20000);
  const [form, setForm] = useState<Record<string, number>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (quota.data) {
      setForm({
        max_vms: quota.data.max_vms,
        max_vcpu: quota.data.max_vcpu,
        max_memory_mb: quota.data.max_memory_mb,
        max_storage_gb: quota.data.max_storage_gb,
        max_public_ips: quota.data.max_public_ips,
        max_active_jobs: quota.data.max_active_jobs,
      });
    }
  }, [quota.data]);

  const save = async () => {
    setError(null);
    setMessage(null);
    try {
      await api<Quota>("/quotas", { method: "PUT", body: form });
      setMessage("Quota updated");
      quota.reload();
      usage.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  };

  return (
    <div>
      <PageHeader
        title="Quotas & capacity"
        description="Organization limits are enforced with conditional UPDATE statements, so concurrent provisioning cannot exceed them."
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && (
        <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Utilisation" subtitle="Used against configured limits">
          <div className="space-y-4">
            {(usage.data ?? []).map((item) => (
              <Progress key={item.resource} label={item.resource} value={item.used} max={item.limit} />
            ))}
            {(usage.data ?? []).length === 0 && <p className="text-xs text-slate-500">Loading usage…</p>}
          </div>
        </Panel>

        <Panel title="Limits" subtitle={can("quota:manage") ? "Editable by organization owners" : "Read-only for your role"}>
          <div className="grid gap-3 sm:grid-cols-2">
            {FIELDS.map((field) => (
              <Field key={field.key} label={field.label} hint={field.hint}>
                <input
                  className="input"
                  type="number"
                  min={0}
                  value={form[field.key] ?? 0}
                  disabled={!can("quota:manage")}
                  onChange={(event) => setForm({ ...form, [field.key]: Number(event.target.value) })}
                />
              </Field>
            ))}
          </div>
          {can("quota:manage") && (
            <div className="mt-4">
              <button className="btn-primary" onClick={save}><Save className="h-4 w-4" /> Save limits</button>
            </div>
          )}
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="How enforcement works">
          <ol className="space-y-2 text-xs leading-relaxed text-slate-400">
            <li><span className="mono text-slate-200">1.</span> The API opens one transaction for the whole request.</li>
            <li><span className="mono text-slate-200">2.</span> Quota is reserved with a conditional UPDATE (<span className="mono">used + requested &lt;= limit</span>).</li>
            <li><span className="mono text-slate-200">3.</span> Node capacity is reserved the same way; the scheduler's candidate is re-checked atomically.</li>
            <li><span className="mono text-slate-200">4.</span> VM, job and outbox event are written; anything failing rolls the whole thing back.</li>
            <li><span className="mono text-slate-200">5.</span> On failure or deletion, quota and capacity are returned with clamped decrements.</li>
          </ol>
        </Panel>
        <Panel title="Concurrency guarantees">
          <div className="space-y-2 text-xs leading-relaxed text-slate-400">
            <p>
              For SQLite the write lock serialises transactions; for PostgreSQL the conditional UPDATE takes row locks.
              Either way the database, not Python, decides the winner.
            </p>
            <p>
              Tests <span className="mono">test_concurrent_quota_reservations_cannot_oversubscribe</span> and{" "}
              <span className="mono">test_concurrent_capacity_reservation_is_atomic</span> exercise eight and six
              simultaneous writers respectively.
            </p>
            <Notice>Reservations are time-bounded and reclaimed by the reconciliation engine if a worker disappears.</Notice>
          </div>
        </Panel>
      </div>
    </div>
  );
}
