import { useState } from "react";
import { Link } from "react-router-dom";
import { Play, Plus, RefreshCw, Square, Trash2 } from "lucide-react";
import { api, query } from "../api";
import { useApi, formatDate, formatBytes } from "../hooks";
import { useAuth } from "../auth";
import type { Page, VM, VMStatus } from "../types";
import { Badge, EmptyState, ErrorBox, PageHeader, Panel, Pagination, Spinner } from "../components/ui";

const STATUSES: Array<VMStatus | ""> = [
  "",
  "queued",
  "provisioning",
  "running",
  "stopped",
  "failed",
  "deleting",
];

export default function VMs() {
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<string>("");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const path = `/vms${query({ page, page_size: 20, status, search })}`;
  const { data, loading, error: loadError, reload } = useApi<Page<VM>>(path, [page, status, search], 4000);

  const act = async (vm: VM, action: "start" | "stop" | "restart" | "delete") => {
    if (action === "delete" && !window.confirm(`Delete ${vm.name}? Capacity is released after the worker confirms.`)) {
      return;
    }
    setBusy(vm.id);
    setError(null);
    setMessage(null);
    try {
      if (action === "delete") {
        await api(`/vms/${vm.id}`, { method: "DELETE" });
        setMessage(`Deletion of ${vm.name} queued`);
      } else {
        await api(`/vms/${vm.id}/actions/${action}`, { method: "POST" });
        setMessage(`${action} queued for ${vm.name}`);
      }
      reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Virtual machines"
        description="Organization-scoped inventory. Lifecycle changes are executed asynchronously by the provisioning workers."
        actions={
          can("vm:create") && (
            <Link to="/vms/new" className="btn-primary">
              <Plus className="h-4 w-4" /> New VM
            </Link>
          )
        }
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && (
        <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          {message}
        </div>
      )}

      <Panel bodyClassName="p-0">
        <div className="flex flex-wrap items-center gap-2 border-b border-surface-700/60 px-4 py-3">
          <input
            className="input max-w-xs"
            placeholder="Search name or hostname"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
          />
          <select
            className="input max-w-40"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
          >
            {STATUSES.map((value) => (
              <option key={value || "all"} value={value}>
                {value ? value : "All states"}
              </option>
            ))}
          </select>
          <button className="btn-ghost ml-auto" onClick={reload} title="Refresh">
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        </div>

        {loading && !data ? (
          <div className="p-4"><Spinner /></div>
        ) : loadError ? (
          <div className="p-4"><ErrorBox message={loadError} /></div>
        ) : (data?.items.length ?? 0) === 0 ? (
          <div className="p-4">
            <EmptyState title="No virtual machines" hint="Provision one to exercise quota, placement and the provisioning pipeline." />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[960px]">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-2">Name</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">Size</th>
                  <th className="px-4 py-2">Placement</th>
                  <th className="px-4 py-2">Network</th>
                  <th className="px-4 py-2">Created</th>
                  <th className="px-4 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items ?? []).map((vm) => (
                  <tr key={vm.id} className="hover:bg-surface-800/40">
                    <td className="table-cell">
                      <Link to={`/vms/${vm.id}`} className="font-medium text-slate-100 hover:text-nexus-200">
                        {vm.name}
                      </Link>
                      <p className="mono text-[11px] text-slate-500">
                        {vm.image} · {vm.id}
                      </p>
                    </td>
                    <td className="table-cell"><Badge value={vm.status} /></td>
                    <td className="table-cell text-slate-300">
                      {vm.vcpu} vCPU · {formatBytes(vm.memory_mb)} · {vm.disk_gb} GB
                    </td>
                    <td className="table-cell text-slate-400">
                      {vm.region} / {vm.availability_zone}
                    </td>
                    <td className="table-cell mono text-slate-400">{vm.public_ip ?? "—"}</td>
                    <td className="table-cell text-slate-400">{formatDate(vm.created_at)}</td>
                    <td className="table-cell">
                      <div className="flex justify-end gap-1">
                        {can("vm:power") && vm.status === "stopped" && (
                          <button className="btn-ghost px-2 py-1" title="Start" disabled={busy === vm.id} onClick={() => act(vm, "start")}>
                            <Play className="h-3.5 w-3.5" />
                          </button>
                        )}
                        {can("vm:power") && vm.status === "running" && (
                          <>
                            <button className="btn-ghost px-2 py-1" title="Stop" disabled={busy === vm.id} onClick={() => act(vm, "stop")}>
                              <Square className="h-3.5 w-3.5" />
                            </button>
                            <button className="btn-ghost px-2 py-1" title="Restart" disabled={busy === vm.id} onClick={() => act(vm, "restart")}>
                              <RefreshCw className="h-3.5 w-3.5" />
                            </button>
                          </>
                        )}
                        {can("vm:delete") && vm.status !== "deleting" && (
                          <button className="btn-ghost px-2 py-1 text-rose-300" title="Delete" disabled={busy === vm.id} onClick={() => act(vm, "delete")}>
                            <Trash2 className="h-3.5 w-3.5" />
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
        <div className="px-4 pb-3">
          <Pagination meta={data?.meta} onPage={setPage} />
        </div>
      </Panel>
    </div>
  );
}
