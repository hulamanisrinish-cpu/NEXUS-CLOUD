import { useState } from "react";
import { Play, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { Page, ReconcileIssue, ReconcileRun } from "../types";
import { Badge, EmptyState, ErrorBox, Notice, PageHeader, Panel, Pagination, Spinner } from "../components/ui";

export default function Reconciliation() {
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const [dryRun, setDryRun] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const runs = useApi<Page<ReconcileRun>>(`/reconciliation/runs?page=${page}&page_size=10`, [page]);
  const issues = useApi<Page<ReconcileIssue>>("/reconciliation/issues?resolved=false", [], 20000);

  const run = async () => {
    setError(null); setMessage(null);
    try {
      const result = await api<ReconcileRun>("/reconciliation/run", { method: "POST", body: { dry_run: dryRun } });
      setMessage(`Reconciliation ${result.status}: ${result.resources_checked} checked, ${result.discrepancy_count} discrepancies, ${result.autohealed_count} autohealed`);
      runs.reload();
      issues.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reconciliation failed");
    }
  };

  const resolve = async (issue: ReconcileIssue) => {
    setError(null);
    try {
      await api(`/reconciliation/issues/${issue.id}/resolve`, { method: "POST" });
      issues.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resolve failed");
    }
  };

  return (
    <div>
      <PageHeader
        title="Reconciliation"
        description="Compare desired state in PostgreSQL with observed provider state. Discrepancies are recorded; destructive repair is never automatic."
        actions={
          can("reconcile:run") && (
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-2 text-xs text-slate-400">
                <input type="checkbox" className="h-4 w-4 rounded border-surface-600 bg-surface-900" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
                Dry run
              </label>
              <button className="btn-primary" onClick={run}><Play className="h-4 w-4" /> Run now</button>
            </div>
          )
        }
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>}

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Runs" bodyClassName="p-0">
          {runs.loading && !runs.data ? <div className="p-4"><Spinner /></div> : (
            <>
              <table className="w-full">
                <thead className="table-head">
                  <tr><th className="px-4 py-2">Run</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Checked</th><th className="px-4 py-2">Issues</th><th className="px-4 py-2">Autohealed</th><th className="px-4 py-2">Started</th></tr>
                </thead>
                <tbody>
                  {(runs.data?.items ?? []).map((item) => (
                    <tr key={item.id}>
                      <td className="table-cell mono text-slate-400">#{item.id}</td>
                      <td className="table-cell"><Badge value={item.status} /></td>
                      <td className="table-cell text-slate-300">{item.resources_checked}</td>
                      <td className="table-cell text-slate-300">{item.discrepancy_count}</td>
                      <td className="table-cell text-slate-300">{item.autohealed_count}</td>
                      <td className="table-cell text-slate-400">{formatDate(item.started_at)}</td>
                    </tr>
                  ))}
                  {(runs.data?.items.length ?? 0) === 0 && <tr><td className="table-cell text-slate-500" colSpan={6}>No runs yet.</td></tr>}
                </tbody>
              </table>
              <div className="px-4 pb-3"><Pagination meta={runs.data?.meta} onPage={setPage} /></div>
            </>
          )}
        </Panel>

        <Panel title="Open issues" subtitle="Unresolved discrepancies" bodyClassName="p-0">
          <ul className="max-h-[420px] divide-y divide-surface-800/70 overflow-y-auto">
            {(issues.data?.items ?? []).map((issue) => (
              <li key={issue.id} className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge value={issue.severity} />
                  <span className="mono text-xs text-slate-200">{issue.kind}</span>
                  {issue.virtual_machine_id && <span className="text-[11px] text-slate-500">vm #{issue.virtual_machine_id}</span>}
                  {can("reconcile:run") && (
                    <button className="btn-ghost ml-auto px-2 py-0.5 text-[11px]" onClick={() => resolve(issue)}>Mark resolved</button>
                  )}
                </div>
                <p className="mt-1 text-[11px] text-slate-500">{issue.provider_ref ?? "no provider reference"} · {formatDate(issue.created_at)}</p>
                <pre className="mono mt-1 overflow-x-auto whitespace-pre-wrap text-[10px] text-slate-500">{JSON.stringify(issue.details)}</pre>
              </li>
            ))}
            {(issues.data?.items.length ?? 0) === 0 && <li className="p-4"><EmptyState title="No open issues" hint="Run a reconciliation to compare state." /></li>}
          </ul>
        </Panel>
      </div>

      <div className="mt-4">
        <Panel title="Safety policy" actions={<ShieldCheck className="h-4 w-4 text-emerald-300" />}>
          <div className="grid gap-3 text-xs leading-relaxed text-slate-400 sm:grid-cols-3">
            <div className="rounded-lg border border-surface-700/60 p-3">
              <p className="font-semibold text-slate-200">Detected</p>
              <p className="mt-1">Missing or unexpected instances, configuration drift, state mismatch, stale reservations, orphaned volumes.</p>
            </div>
            <div className="rounded-lg border border-surface-700/60 p-3">
              <p className="font-semibold text-slate-200">Automatic</p>
              <p className="mt-1">Expired reservations are released. State autoheal happens only when <span className="mono">RECONCILE_AUTOHEAL_STATE</span> is enabled.</p>
            </div>
            <div className="rounded-lg border border-surface-700/60 p-3">
              <p className="font-semibold text-slate-200">Never automatic</p>
              <p className="mt-1">Unexpected provider instances are reported, never deleted; volume detachment requires an operator.</p>
            </div>
          </div>
          <div className="mt-3"><Notice>Reconciling the mock provider compares against the <span className="mono">simulated_instances</span> table, which is the simulated external world.</Notice></div>
        </Panel>
      </div>
    </div>
  );
}
