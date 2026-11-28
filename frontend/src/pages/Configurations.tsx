import { useState } from "react";
import { Save, SlidersHorizontal } from "lucide-react";
import { api } from "../api";
import { useApi, formatBytes } from "../hooks";
import { useAuth } from "../auth";
import type { Page, VM } from "../types";
import { Badge, ErrorBox, Field, Notice, PageHeader, Panel } from "../components/ui";

const IMAGES = ["ubuntu-24.04", "ubuntu-22.04", "debian-12", "fedora-40", "rocky-9", "alpine-3.20", "windows-server-2022"];
const REGIONS = ["eu-central", "us-east", "us-west", "ap-south"];
const ZONES = ["az-1", "az-2", "az-3"];

export default function Configurations() {
  const { can } = useAuth();
  const machines = useApi<Page<VM>>("/vms?page_size=100");
  const [selected, setSelected] = useState<VM | null>(null);
  const [form, setForm] = useState({ vcpu: 2, memory_mb: 2048, disk_gb: 40 });
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const choose = (vm: VM) => {
    setSelected(vm);
    setForm({ vcpu: vm.vcpu, memory_mb: vm.memory_mb, disk_gb: vm.disk_gb });
    setMessage(null);
    setError(null);
  };

  const save = async () => {
    if (!selected) return;
    setError(null);
    setMessage(null);
    try {
      await api(`/vms/${selected.id}`, {
        method: "PATCH",
        body: { vcpu: Number(form.vcpu), memory_mb: Number(form.memory_mb), disk_gb: Number(form.disk_gb) },
      });
      setMessage(`${selected.name} resized; quota and node reservations adjusted`);
      machines.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resize failed");
    }
  };

  return (
    <div>
      <PageHeader
        title="Resource configuration"
        description="Inspect declared sizing and resize stopped machines. A resize adjusts organization quota and the compute node reservation in the same transaction."
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && (
        <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Machines" className="lg:col-span-2" bodyClassName="p-0">
          <div className="max-h-[520px] overflow-y-auto">
            <table className="w-full min-w-[640px]">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-2">Name</th>
                  <th className="px-4 py-2">State</th>
                  <th className="px-4 py-2">vCPU</th>
                  <th className="px-4 py-2">Memory</th>
                  <th className="px-4 py-2">Disk</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody>
                {(machines.data?.items ?? []).map((vm) => (
                  <tr key={vm.id} className={selected?.id === vm.id ? "bg-nexus-500/5" : "hover:bg-surface-800/40"}>
                    <td className="table-cell text-slate-200">{vm.name}</td>
                    <td className="table-cell"><Badge value={vm.status} /></td>
                    <td className="table-cell text-slate-300">{vm.vcpu}</td>
                    <td className="table-cell text-slate-300">{formatBytes(vm.memory_mb)}</td>
                    <td className="table-cell text-slate-300">{vm.disk_gb} GB</td>
                    <td className="table-cell text-right">
                      <button className="btn-ghost px-2 py-1 text-xs" onClick={() => choose(vm)}>Configure</button>
                    </td>
                  </tr>
                ))}
                {(machines.data?.items.length ?? 0) === 0 && (
                  <tr><td className="table-cell text-slate-500" colSpan={6}>No machines yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </Panel>

        <div className="space-y-4">
          <Panel title="Resize" subtitle={selected ? `${selected.name} · ${selected.status}` : "Select a machine"}>
            {selected ? (
              <div className="space-y-3">
                {selected.status !== "stopped" && selected.status !== "failed" && (
                  <Notice tone="warn">Resizing is only allowed while the machine is stopped or failed.</Notice>
                )}
                <Field label="vCPU">
                  <input className="input" type="number" min={1} max={64} value={form.vcpu} onChange={(e) => setForm({ ...form, vcpu: Number(e.target.value) })} />
                </Field>
                <Field label="Memory (MB)">
                  <input className="input" type="number" min={512} step={256} value={form.memory_mb} onChange={(e) => setForm({ ...form, memory_mb: Number(e.target.value) })} />
                </Field>
                <Field label="Disk (GB)">
                  <input className="input" type="number" min={10} value={form.disk_gb} onChange={(e) => setForm({ ...form, disk_gb: Number(e.target.value) })} />
                </Field>
                <button className="btn-primary w-full" onClick={save} disabled={!can("vm:update")}>
                  <Save className="h-4 w-4" /> Apply resize
                </button>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Choose a virtual machine from the list.</p>
            )}
          </Panel>

          <Panel title="Supported configuration" subtitle="Validated by the API schema">
            <div className="space-y-3 text-xs text-slate-400">
              <div>
                <p className="label">Images</p>
                <div className="flex flex-wrap gap-1">
                  {IMAGES.map((image) => (
                    <span key={image} className="rounded-md border border-surface-600 bg-surface-800/60 px-1.5 py-0.5 mono text-[10px]">{image}</span>
                  ))}
                </div>
              </div>
              <div>
                <p className="label">Regions</p>
                <div className="flex flex-wrap gap-1">
                  {REGIONS.map((region) => (
                    <span key={region} className="rounded-md border border-surface-600 bg-surface-800/60 px-1.5 py-0.5 mono text-[10px]">{region}</span>
                  ))}
                </div>
              </div>
              <div>
                <p className="label">Availability zones</p>
                <div className="flex flex-wrap gap-1">
                  {ZONES.map((zone) => (
                    <span key={zone} className="rounded-md border border-surface-600 bg-surface-800/60 px-1.5 py-0.5 mono text-[10px]">{zone}</span>
                  ))}
                </div>
              </div>
              <div className="flex items-center gap-2 pt-1 text-[11px] text-slate-500">
                <SlidersHorizontal className="h-3 w-3" /> Memory must be a multiple of 256 MB; disks range 10–2048 GB.
              </div>
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
