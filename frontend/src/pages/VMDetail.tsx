import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Pencil, Play, RefreshCw, Square, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApi, formatBytes, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { Job, Page, Transition, VM } from "../types";
import { Badge, ErrorBox, Field, Modal, PageHeader, Panel, Spinner } from "../components/ui";

export default function VMDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const vm = useApi<VM>(`/vms/${id}`, [], 4000);
  const activity = useApi<Transition[]>(`/vms/${id}/activity`, []);
  const jobs = useApi<Page<Job>>(`/jobs?vm_id=${id}&page_size=10`, [], 4000);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [form, setForm] = useState({ vcpu: 2, memory_mb: 2048, disk_gb: 40 });

  if (vm.loading && !vm.data) return <Spinner label="Loading virtual machine" />;
  if (vm.error) return <ErrorBox message={vm.error} />;
  if (!vm.data) return null;
  const machine = vm.data;

  const act = async (action: "start" | "stop" | "restart" | "delete") => {
    setError(null);
    setMessage(null);
    try {
      if (action === "delete") {
        if (!window.confirm(`Delete ${machine.name}?`)) return;
        await api(`/vms/${machine.id}`, { method: "DELETE" });
      } else {
        await api(`/vms/${machine.id}/actions/${action}`, { method: "POST" });
      }
      setMessage(`${action} queued`);
      vm.reload();
      jobs.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    }
  };

  const openEdit = () => {
    setForm({ vcpu: machine.vcpu, memory_mb: machine.memory_mb, disk_gb: machine.disk_gb });
    setEditing(true);
  };

  const save = async () => {
    setError(null);
    try {
      await api(`/vms/${machine.id}`, {
        method: "PATCH",
        body: { vcpu: Number(form.vcpu), memory_mb: Number(form.memory_mb), disk_gb: Number(form.disk_gb) },
      });
      setEditing(false);
      vm.reload();
      setMessage("Configuration updated");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  };

  return (
    <div>
      <Link to="/vms" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to inventory
      </Link>
      <PageHeader
        title={machine.name}
        description={`${machine.image} · ${machine.region} / ${machine.availability_zone} · provider ${machine.provider}`}
        actions={
          <div className="flex flex-wrap gap-2">
            {can("vm:power") && machine.status === "running" && (
              <>
                <button className="btn-secondary" onClick={() => act("restart")}>
                  <RefreshCw className="h-4 w-4" /> Restart
                </button>
                <button className="btn-secondary" onClick={() => act("stop")}>
                  <Square className="h-4 w-4" /> Stop
                </button>
              </>
            )}
            {can("vm:power") && machine.status === "stopped" && (
              <button className="btn-primary" onClick={() => act("start")}>
                <Play className="h-4 w-4" /> Start
              </button>
            )}
            {can("vm:update") && (
              <button className="btn-secondary" onClick={openEdit}>
                <Pencil className="h-4 w-4" /> Configure
              </button>
            )}
            {can("vm:delete") && machine.status !== "deleting" && (
              <button className="btn-danger" onClick={() => act("delete")}>
                <Trash2 className="h-4 w-4" /> Delete
              </button>
            )}
          </div>
        }
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && (
        <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          {message}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Machine" className="lg:col-span-2">
          <dl className="grid gap-4 sm:grid-cols-2">
            <div><dt className="label">Status</dt><dd><Badge value={machine.status} /></dd></div>
            <div><dt className="label">Public IP</dt><dd className="mono text-slate-200">{machine.public_ip ?? "—"}</dd></div>
            <div><dt className="label">vCPU</dt><dd className="text-slate-200">{machine.vcpu}</dd></div>
            <div><dt className="label">Memory</dt><dd className="text-slate-200">{formatBytes(machine.memory_mb)}</dd></div>
            <div><dt className="label">Disk</dt><dd className="text-slate-200">{machine.disk_gb} GB</dd></div>
            <div><dt className="label">Compute node</dt><dd className="mono text-slate-200">{machine.node_id ?? "—"}</dd></div>
            <div><dt className="label">Provider instance</dt><dd className="mono text-slate-200">{machine.provider_instance_id ?? "not yet provisioned"}</dd></div>
            <div><dt className="label">Created</dt><dd className="text-slate-200">{formatDate(machine.created_at)}</dd></div>
            <div className="sm:col-span-2">
              <dt className="label">Tags</dt>
              <dd className="flex flex-wrap gap-1.5">
                {machine.tags.length === 0 ? <span className="text-sm text-slate-500">none</span> : machine.tags.map((tag) => (
                  <span key={tag} className="rounded-md border border-surface-600 bg-surface-800/70 px-2 py-0.5 text-[11px] text-slate-300">
                    {tag}
                  </span>
                ))}
              </dd>
            </div>
            {machine.error_message && (
              <div className="sm:col-span-2">
                <dt className="label">Last error</dt>
                <dd className="rounded-lg border border-rose-500/30 bg-rose-500/5 px-3 py-2 text-xs text-rose-200">
                  {machine.error_message}
                </dd>
              </div>
            )}
          </dl>
        </Panel>

        <Panel title="Lifecycle history" subtitle="Every transition is recorded">
          <ol className="space-y-3">
            {(activity.data ?? []).map((transition) => (
              <li key={transition.id} className="relative border-l border-surface-700 pl-3">
                <span className="absolute -left-[5px] top-1.5 h-2 w-2 rounded-full bg-nexus-400" />
                <div className="flex items-center gap-2 text-xs">
                  <Badge value={transition.to_status} />
                  <span className="text-slate-500">{formatDate(transition.created_at)}</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-400">{transition.reason ?? "—"}</p>
              </li>
            ))}
            {(activity.data ?? []).length === 0 && <p className="text-xs text-slate-500">No transitions recorded.</p>}
          </ol>
        </Panel>
      </div>

      <Panel title="Provisioning jobs" subtitle="Async operations for this machine" className="mt-4" bodyClassName="p-0">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px]">
            <thead className="table-head">
              <tr>
                <th className="px-4 py-2">Job</th>
                <th className="px-4 py-2">Type</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Attempts</th>
                <th className="px-4 py-2">Error</th>
                <th className="px-4 py-2">Created</th>
              </tr>
            </thead>
            <tbody>
              {(jobs.data?.items ?? []).map((job) => (
                <tr key={job.id}>
                  <td className="table-cell mono text-slate-400">#{job.id}</td>
                  <td className="table-cell capitalize text-slate-300">{job.job_type}</td>
                  <td className="table-cell"><Badge value={job.status} /></td>
                  <td className="table-cell text-slate-400">{job.attempts} / {job.max_attempts}</td>
                  <td className="table-cell text-xs text-rose-300">{job.last_error ?? "—"}</td>
                  <td className="table-cell text-slate-400">{formatDate(job.created_at)}</td>
                </tr>
              ))}
              {(jobs.data?.items.length ?? 0) === 0 && (
                <tr><td className="table-cell text-slate-500" colSpan={6}>No jobs.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>

      <Modal open={editing} title={`Configure ${machine.name}`} onClose={() => setEditing(false)}>
        {machine.status !== "stopped" && machine.status !== "failed" && (
          <div className="mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            Resizing requires the VM to be stopped. Power actions above can stop it first.
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="vCPU">
            <input className="input" type="number" min={1} max={64} value={form.vcpu} onChange={(e) => setForm({ ...form, vcpu: Number(e.target.value) })} />
          </Field>
          <Field label="Memory (MB)" hint="Multiple of 256">
            <input className="input" type="number" min={512} step={256} value={form.memory_mb} onChange={(e) => setForm({ ...form, memory_mb: Number(e.target.value) })} />
          </Field>
          <Field label="Disk (GB)">
            <input className="input" type="number" min={10} value={form.disk_gb} onChange={(e) => setForm({ ...form, disk_gb: Number(e.target.value) })} />
          </Field>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button className="btn-secondary" onClick={() => setEditing(false)}>Cancel</button>
          <button className="btn-primary" onClick={save}>Apply configuration</button>
        </div>
      </Modal>
    </div>
  );
}
