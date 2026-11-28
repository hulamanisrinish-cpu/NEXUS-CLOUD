import { useState } from "react";
import { Cpu, Plus } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { Node } from "../types";
import { Badge, ErrorBox, Field, Notice, PageHeader, Panel, Progress, Spinner } from "../components/ui";

export default function Nodes() {
  const { me } = useAuth();
  const nodes = useApi<Node[]>("/compute-nodes", [], 15000);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    name: "",
    region: "eu-central",
    availability_zone: "az-1",
    total_vcpu: 32,
    total_memory_mb: 131072,
    total_storage_gb: 2000,
  });

  const create = async () => {
    setError(null);
    try {
      await api("/compute-nodes", { method: "POST", body: form });
      setOpen(false);
      nodes.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not register node");
    }
  };

  const setStatus = async (node: Node, status: string, schedulable: boolean) => {
    setError(null);
    try {
      await api(`/compute-nodes/${node.id}`, { method: "PATCH", body: { status, is_schedulable: schedulable } });
      nodes.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  };

  return (
    <div>
      <PageHeader
        title="Compute nodes"
        description="Platform-owned scheduling targets. Reserved counters are only mutated by atomic conditional updates during placement."
        actions={
          me?.is_superuser && (
            <button className="btn-secondary" onClick={() => setOpen((value) => !value)}>
              <Plus className="h-4 w-4" /> Register node
            </button>
          )
        }
      />

      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {open && me?.is_superuser && (
        <Panel title="Register compute node" className="mb-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Name"><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Region">
              <select className="input" value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })}>
                {["eu-central", "us-east", "us-west", "ap-south"].map((region) => <option key={region}>{region}</option>)}
              </select>
            </Field>
            <Field label="Availability zone">
              <select className="input" value={form.availability_zone} onChange={(e) => setForm({ ...form, availability_zone: e.target.value })}>
                {["az-1", "az-2", "az-3"].map((zone) => <option key={zone}>{zone}</option>)}
              </select>
            </Field>
            <Field label="vCPU"><input className="input" type="number" value={form.total_vcpu} onChange={(e) => setForm({ ...form, total_vcpu: Number(e.target.value) })} /></Field>
            <Field label="Memory (MB)"><input className="input" type="number" value={form.total_memory_mb} onChange={(e) => setForm({ ...form, total_memory_mb: Number(e.target.value) })} /></Field>
            <Field label="Storage (GB)"><input className="input" type="number" value={form.total_storage_gb} onChange={(e) => setForm({ ...form, total_storage_gb: Number(e.target.value) })} /></Field>
          </div>
          <div className="mt-3"><button className="btn-primary" onClick={create} disabled={form.name.length < 2}>Register</button></div>
        </Panel>
      )}

      {nodes.loading && !nodes.data ? (
        <Spinner label="Loading node inventory" />
      ) : nodes.error ? (
        <ErrorBox message={nodes.error} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {(nodes.data ?? []).map((node) => (
            <Panel
              key={node.id}
              title={node.name}
              subtitle={`${node.region} · ${node.availability_zone} · provider ${node.provider}`}
              actions={<Badge value={node.status} />}
            >
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-2 text-center text-[11px] text-slate-500">
                  <div className="rounded-md border border-surface-700/60 py-1.5">
                    <p className="mono text-sm text-slate-200">{node.total_vcpu}</p>vCPU
                  </div>
                  <div className="rounded-md border border-surface-700/60 py-1.5">
                    <p className="mono text-sm text-slate-200">{Math.round(node.total_memory_mb / 1024)}</p>GB RAM
                  </div>
                  <div className="rounded-md border border-surface-700/60 py-1.5">
                    <p className="mono text-sm text-slate-200">{node.total_storage_gb}</p>GB disk
                  </div>
                </div>
                <Progress label="vCPU reserved" value={node.reserved_vcpu} max={node.total_vcpu} compact />
                <Progress
                  label="Memory reserved"
                  value={Math.round(node.reserved_memory_mb / 1024)}
                  max={Math.round(node.total_memory_mb / 1024)}
                  compact
                />
                <Progress label="Storage reserved" value={node.reserved_storage_gb} max={node.total_storage_gb} compact />
                <div className="flex items-center justify-between text-[11px] text-slate-500">
                  <span className="flex items-center gap-1"><Cpu className="h-3 w-3" /> utilization {Math.round(node.utilization * 100)}%</span>
                  <span>heartbeat {formatDate(node.last_heartbeat_at)}</span>
                </div>
                {me?.is_superuser && (
                  <div className="flex flex-wrap gap-2 border-t border-surface-700/60 pt-2">
                    <button className="btn-secondary px-2 py-1 text-xs" onClick={() => setStatus(node, "online", true)}>Set online</button>
                    <button className="btn-secondary px-2 py-1 text-xs" onClick={() => setStatus(node, "maintenance", false)}>Maintenance</button>
                    <button className="btn-secondary px-2 py-1 text-xs" onClick={() => setStatus(node, "offline", false)}>Offline</button>
                  </div>
                )}
              </div>
            </Panel>
          ))}
        </div>
      )}

      <div className="mt-4">
        <Notice>
          Node registration is restricted to platform administrators. Oversubscription factors are configuration values
          (default 1.0) and must be set explicitly to allow over-commit.
        </Notice>
      </div>
    </div>
  );
}
