import { useState } from "react";
import { Camera, Link2, Plus, Trash2, Unlink } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { Page, Snapshot, VM, Volume } from "../types";
import { Badge, EmptyState, ErrorBox, Field, Modal, Notice, PageHeader, Panel } from "../components/ui";

export default function Storage() {
  const { can } = useAuth();
  const volumes = useApi<Volume[]>("/volumes", [], 15000);
  const vms = useApi<Page<VM>>("/vms?page_size=100", [], 15000);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "", size_gb: 100 });
  const [attachFor, setAttachFor] = useState<Volume | null>(null);
  const [attachVm, setAttachVm] = useState<number | "">("");
  const [snapshotFor, setSnapshotFor] = useState<Volume | null>(null);
  const [snapshotName, setSnapshotName] = useState("pre-change");
  const snapshots = useApi<Snapshot[]>(snapshotFor ? `/volumes/${snapshotFor.id}/snapshots` : null, [snapshotFor?.id]);

  const fail = (err: unknown, fallback: string) => setError(err instanceof Error ? err.message : fallback);

  const create = async () => {
    setError(null); setMessage(null);
    try {
      await api("/volumes", { method: "POST", body: { name: form.name, size_gb: Number(form.size_gb) } });
      volumes.reload();
      setMessage("Volume created; storage quota reserved");
      setForm({ name: "", size_gb: 100 });
    } catch (err) { fail(err, "Could not create volume"); }
  };

  const attach = async () => {
    if (!attachFor || !attachVm) return;
    setError(null);
    try {
      await api(`/volumes/${attachFor.id}/attach`, { method: "POST", body: { virtual_machine_id: Number(attachVm) } });
      setAttachFor(null);
      volumes.reload();
    } catch (err) { fail(err, "Attach failed"); }
  };

  const detach = async (volume: Volume) => {
    setError(null);
    try {
      await api(`/volumes/${volume.id}/detach`, { method: "POST" });
      volumes.reload();
    } catch (err) { fail(err, "Detach failed"); }
  };

  const remove = async (volume: Volume) => {
    if (!window.confirm(`Delete volume ${volume.name}?`)) return;
    setError(null);
    try {
      await api(`/volumes/${volume.id}`, { method: "DELETE" });
      volumes.reload();
    } catch (err) { fail(err, "Delete failed"); }
  };

  const createSnapshot = async () => {
    if (!snapshotFor) return;
    setError(null);
    try {
      await api(`/volumes/${snapshotFor.id}/snapshots`, { method: "POST", body: { name: snapshotName } });
      snapshots.reload();
      setMessage("Snapshot metadata recorded");
    } catch (err) { fail(err, "Snapshot failed"); }
  };

  return (
    <div>
      <PageHeader
        title="Storage"
        description="Persistent volumes, attachments and snapshot metadata. Attaching requires a volume and VM in the same organization."
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>}

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Volumes" className="xl:col-span-2" bodyClassName="p-0">
          {(volumes.data ?? []).length === 0 ? (
            <div className="p-4"><EmptyState title="No volumes" hint="Create one to reserve storage quota." /></div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px]">
                <thead className="table-head">
                  <tr>
                    <th className="px-4 py-2">Name</th>
                    <th className="px-4 py-2">Size</th>
                    <th className="px-4 py-2">Status</th>
                    <th className="px-4 py-2">Attached VM</th>
                    <th className="px-4 py-2">Created</th>
                    <th className="px-4 py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {(volumes.data ?? []).map((volume) => (
                    <tr key={volume.id} className="hover:bg-surface-800/40">
                      <td className="table-cell">
                        <p className="text-slate-200">{volume.name}</p>
                        <p className="mono text-[11px] text-slate-500">{volume.provider}</p>
                      </td>
                      <td className="table-cell text-slate-300">{volume.size_gb} GB</td>
                      <td className="table-cell"><Badge value={volume.status} /></td>
                      <td className="table-cell text-slate-400">{volume.attached_vm_id ?? "—"}</td>
                      <td className="table-cell text-slate-400">{formatDate(volume.created_at)}</td>
                      <td className="table-cell">
                        <div className="flex justify-end gap-1">
                          <button className="btn-ghost px-2 py-1" title="Snapshots" onClick={() => { setSnapshotFor(volume); setSnapshotName(`snap-${volume.name}`); }}>
                            <Camera className="h-3.5 w-3.5" />
                          </button>
                          {can("volume:manage") && volume.attached_vm_id === null && (
                            <button className="btn-ghost px-2 py-1" title="Attach" onClick={() => { setAttachFor(volume); setAttachVm(""); }}>
                              <Link2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                          {can("volume:manage") && volume.attached_vm_id !== null && (
                            <button className="btn-ghost px-2 py-1" title="Detach" onClick={() => detach(volume)}>
                              <Unlink className="h-3.5 w-3.5" />
                            </button>
                          )}
                          {can("volume:manage") && (
                            <button className="btn-ghost px-2 py-1 text-rose-300" title="Delete" onClick={() => remove(volume)}>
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
        </Panel>

        <div className="space-y-4">
          {can("volume:manage") && (
            <Panel title="Create volume">
              <div className="space-y-2">
                <Field label="Name" hint="Lowercase, digits and hyphens."><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
                <Field label="Size (GB)"><input className="input" type="number" min={1} value={form.size_gb} onChange={(e) => setForm({ ...form, size_gb: Number(e.target.value) })} /></Field>
                <button className="btn-primary w-full" onClick={create} disabled={form.name.length < 2}>
                  <Plus className="h-4 w-4" /> Create volume
                </button>
              </div>
            </Panel>
          )}
          <Panel title="Semantics">
            <div className="space-y-2 text-xs leading-relaxed text-slate-400">
              <p>Storage quota is reserved at creation and released on delete.</p>
              <p>Attachments are rejected across tenants and when the volume is not available.</p>
              <p>Snapshots are metadata-only records; no external storage snapshot is claimed.</p>
              <Notice>Volume and snapshot identifiers are provider-abstraction placeholders while the mock provider is active.</Notice>
            </div>
          </Panel>
        </div>
      </div>

      <Modal open={Boolean(attachFor)} title={`Attach ${attachFor?.name ?? ""}`} onClose={() => setAttachFor(null)}>
        <Field label="Virtual machine">
          <select className="input" value={attachVm} onChange={(e) => setAttachVm(e.target.value ? Number(e.target.value) : "")}>
            <option value="">Choose a machine…</option>
            {(vms.data?.items ?? []).map((vm) => (
              <option key={vm.id} value={vm.id}>{vm.name} ({vm.status})</option>
            ))}
          </select>
        </Field>
        <div className="mt-4 flex justify-end gap-2">
          <button className="btn-secondary" onClick={() => setAttachFor(null)}>Cancel</button>
          <button className="btn-primary" onClick={attach} disabled={!attachVm}>Attach</button>
        </div>
      </Modal>

      <Modal open={Boolean(snapshotFor)} title={`Snapshots · ${snapshotFor?.name ?? ""}`} onClose={() => setSnapshotFor(null)}>
        <div className="space-y-3">
          <div className="flex gap-2">
            <input className="input" value={snapshotName} onChange={(e) => setSnapshotName(e.target.value)} />
            <button className="btn-primary shrink-0" onClick={createSnapshot}>Create</button>
          </div>
          <ul className="divide-y divide-surface-800/70 rounded-lg border border-surface-700/60">
            {(snapshots.data ?? []).map((snapshot) => (
              <li key={snapshot.id} className="flex items-center justify-between px-3 py-2 text-xs">
                <span className="text-slate-200">{snapshot.name}</span>
                <span className="text-slate-500">{snapshot.size_gb} GB · {formatDate(snapshot.created_at)}</span>
              </li>
            ))}
            {(snapshots.data ?? []).length === 0 && <li className="px-3 py-4 text-xs text-slate-500">No snapshots.</li>}
          </ul>
        </div>
      </Modal>
    </div>
  );
}
