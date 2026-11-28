import { useState } from "react";
import { Link } from "react-router-dom";
import { Ban, Eye } from "lucide-react";
import { api, query } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { Job, JobStatus, Page } from "../types";
import { Badge, EmptyState, ErrorBox, Modal, PageHeader, Panel, Pagination, Stat, Spinner } from "../components/ui";

const STATUSES: Array<JobStatus | ""> = ["", "queued", "running", "succeeded", "failed", "cancelled"];

export default function Jobs() {
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<string>("");
  const [selected, setSelected] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);

  const jobs = useApi<Page<Job>>(`/jobs${query({ page, page_size: 20, status })}`, [page, status], 4000);
  const summary = useApi<{ by_status: Record<string, number>; total: number }>("/jobs/summary", [], 4000);
  const detail = useApi<Job>(selected ? `/jobs/${selected.id}` : null, [selected?.id]);

  const cancel = async (job: Job) => {
    setError(null);
    try {
      await api(`/jobs/${job.id}/cancel`, { method: "POST" });
      jobs.reload();
      summary.reload();
      setSelected(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed");
    }
  };

  return (
    <div>
      <PageHeader
        title="Provisioning jobs"
        description="Durable database-backed queue. Workers claim jobs with a conditional update, and provider calls are idempotent per request key."
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}

      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Stat label="Total" value={summary.data?.total ?? "—"} />
        <Stat label="Queued" value={summary.data?.by_status.queued ?? "—"} tone="warn" />
        <Stat label="Running" value={summary.data?.by_status.running ?? "—"} />
        <Stat label="Succeeded" value={summary.data?.by_status.succeeded ?? "—"} tone="good" />
        <Stat label="Failed" value={summary.data?.by_status.failed ?? "—"} tone={(summary.data?.by_status.failed ?? 0) > 0 ? "bad" : "default"} />
      </div>

      <Panel bodyClassName="p-0">
        <div className="flex flex-wrap items-center gap-2 border-b border-surface-700/60 px-4 py-3">
          <select
            className="input max-w-44"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
          >
            {STATUSES.map((value) => (
              <option key={value || "all"} value={value}>{value || "All statuses"}</option>
            ))}
          </select>
          <span className="text-[11px] text-slate-500">Auto-refreshing every 4s</span>
        </div>

        {jobs.loading && !jobs.data ? (
          <div className="p-4"><Spinner /></div>
        ) : jobs.error ? (
          <div className="p-4"><ErrorBox message={jobs.error} /></div>
        ) : (jobs.data?.items.length ?? 0) === 0 ? (
          <div className="p-4"><EmptyState title="No provisioning jobs" hint="Create a VM to enqueue work." /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px]">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-2">Job</th>
                  <th className="px-4 py-2">Type</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">VM</th>
                  <th className="px-4 py-2">Attempts</th>
                  <th className="px-4 py-2">Last error</th>
                  <th className="px-4 py-2">Created</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody>
                {(jobs.data?.items ?? []).map((job) => (
                  <tr key={job.id} className="hover:bg-surface-800/40">
                    <td className="table-cell mono text-slate-400">#{job.id}</td>
                    <td className="table-cell capitalize text-slate-300">{job.job_type}</td>
                    <td className="table-cell"><Badge value={job.status} /></td>
                    <td className="table-cell">
                      {job.virtual_machine_id ? (
                        <Link className="link" to={`/vms/${job.virtual_machine_id}`}>#{job.virtual_machine_id}</Link>
                      ) : "—"}
                    </td>
                    <td className="table-cell text-slate-400">{job.attempts} / {job.max_attempts}</td>
                    <td className="table-cell max-w-xs truncate text-xs text-rose-300" title={job.last_error ?? ""}>{job.last_error ?? "—"}</td>
                    <td className="table-cell text-slate-400">{formatDate(job.created_at)}</td>
                    <td className="table-cell text-right">
                      <div className="flex justify-end gap-1">
                        <button className="btn-ghost px-2 py-1" title="Inspect" onClick={() => setSelected(job)}>
                          <Eye className="h-3.5 w-3.5" />
                        </button>
                        {can("job:cancel") && job.status === "queued" && (
                          <button className="btn-ghost px-2 py-1 text-rose-300" title="Cancel" onClick={() => cancel(job)}>
                            <Ban className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="px-4 pb-3"><Pagination meta={jobs.data?.meta} onPage={setPage} /></div>
      </Panel>

      <Modal open={Boolean(selected)} title={`Job #${selected?.id ?? ""}`} onClose={() => setSelected(null)}>
        {detail.data ? (
          <div className="space-y-4">
            <dl className="grid grid-cols-2 gap-3 text-xs">
              <div><dt className="label">Type</dt><dd className="capitalize text-slate-200">{detail.data.job_type}</dd></div>
              <div><dt className="label">Status</dt><dd><Badge value={detail.data.status} /></dd></div>
              <div><dt className="label">Attempts</dt><dd className="text-slate-200">{detail.data.attempts} / {detail.data.max_attempts}</dd></div>
              <div><dt className="label">Available at</dt><dd className="text-slate-200">{formatDate(detail.data.available_at)}</dd></div>
              <div><dt className="label">Started</dt><dd className="text-slate-200">{formatDate(detail.data.started_at)}</dd></div>
              <div><dt className="label">Finished</dt><dd className="text-slate-200">{formatDate(detail.data.finished_at)}</dd></div>
            </dl>
            {detail.data.last_error && <ErrorBox message={detail.data.last_error} />}
            <div>
              <p className="label">Attempt history</p>
              <div className="overflow-hidden rounded-lg border border-surface-700/60">
                <table className="w-full text-xs">
                  <thead className="table-head">
                    <tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">Worker</th><th className="px-3 py-2">Duration</th><th className="px-3 py-2">Error</th></tr>
                  </thead>
                  <tbody>
                    {(detail.data.attempts_history ?? []).map((attempt) => (
                      <tr key={attempt.attempt_no}>
                        <td className="table-cell mono">{attempt.attempt_no}</td>
                        <td className="table-cell"><Badge value={attempt.status} /></td>
                        <td className="table-cell mono text-slate-400">{attempt.worker_id ?? "—"}</td>
                        <td className="table-cell text-slate-400">{attempt.duration_ms ? `${attempt.duration_ms} ms` : "—"}</td>
                        <td className="table-cell text-rose-300">{attempt.error ?? "—"}</td>
                      </tr>
                    ))}
                    {(detail.data.attempts_history ?? []).length === 0 && (
                      <tr><td className="table-cell text-slate-500" colSpan={5}>No attempts recorded.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : (
          <Spinner label="Loading job" />
        )}
      </Modal>
    </div>
  );
}
