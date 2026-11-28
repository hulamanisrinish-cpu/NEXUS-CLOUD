import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { IPAllocation, Network, SecurityGroup, Subnet } from "../types";
import { Badge, EmptyState, ErrorBox, Field, Notice, PageHeader, Panel } from "../components/ui";

export default function Networking() {
  const { can } = useAuth();
  const networks = useApi<Network[]>("/networks");
  const allocations = useApi<IPAllocation[]>("/networks/ip-allocations/all", [], 15000);
  const groups = useApi<SecurityGroup[]>("/networks/security-groups/all");
  const [selected, setSelected] = useState<number | null>(null);
  const subnets = useApi<Subnet[]>(selected ? `/networks/${selected}/subnets` : null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [networkForm, setNetworkForm] = useState({ name: "", cidr: "10.50.0.0/16", region: "eu-central" });
  const [subnetForm, setSubnetForm] = useState({ name: "", cidr: "10.50.10.0/24" });
  const [groupForm, setGroupForm] = useState({ name: "", description: "", port: 443 });

  const fail = (err: unknown, fallback: string) => setError(err instanceof Error ? err.message : fallback);

  const createNetwork = async () => {
    setError(null); setMessage(null);
    try {
      const network = await api<Network>("/networks", { method: "POST", body: networkForm });
      setSelected(network.id);
      networks.reload();
      setMessage(`Network ${network.name} created`);
    } catch (err) { fail(err, "Could not create network"); }
  };

  const createSubnet = async () => {
    if (!selected) return;
    setError(null);
    try {
      await api(`/networks/${selected}/subnets`, { method: "POST", body: subnetForm });
      subnets.reload();
      setMessage("Subnet created");
    } catch (err) { fail(err, "Could not create subnet"); }
  };

  const allocate = async (kind: "private" | "public") => {
    if (!subnets.data?.length) { setError("Create a subnet first"); return; }
    setError(null);
    try {
      await api("/networks/ip-allocations", {
        method: "POST",
        body: { subnet_id: subnets.data[0].id, kind },
      });
      allocations.reload();
      setMessage(`${kind} IP allocated`);
    } catch (err) { fail(err, "Allocation failed"); }
  };

  const release = async (allocation: IPAllocation) => {
    setError(null);
    try {
      await api(`/networks/ip-allocations/${allocation.id}`, { method: "DELETE" });
      allocations.reload();
    } catch (err) { fail(err, "Release failed"); }
  };

  const createGroup = async () => {
    setError(null);
    try {
      await api("/networks/security-groups", {
        method: "POST",
        body: {
          name: groupForm.name,
          description: groupForm.description,
          rules: [{
            direction: "ingress",
            protocol: "tcp",
            port_min: Number(groupForm.port),
            port_max: Number(groupForm.port),
            source_cidr: "0.0.0.0/0",
            description: "console rule",
          }],
        },
      });
      groups.reload();
      setMessage("Security group created");
    } catch (err) { fail(err, "Could not create security group"); }
  };

  return (
    <div>
      <PageHeader
        title="Networking"
        description="Virtual networks, CIDR-validated subnets, conflict-free IP allocation and firewall rule metadata."
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>}

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Networks" bodyClassName="p-0">
          <ul className="divide-y divide-surface-800/70">
            {(networks.data ?? []).map((network) => (
              <li key={network.id}>
                <button
                  className={`w-full px-4 py-3 text-left transition hover:bg-surface-800/50 ${selected === network.id ? "bg-nexus-500/5" : ""}`}
                  onClick={() => setSelected(network.id)}
                >
                  <p className="text-sm text-slate-200">{network.name}</p>
                  <p className="mono text-[11px] text-slate-500">{network.cidr} · {network.region}</p>
                </button>
              </li>
            ))}
            {(networks.data ?? []).length === 0 && <li className="p-4"><EmptyState title="No networks" /></li>}
          </ul>
          {can("network:manage") && (
            <div className="space-y-2 border-t border-surface-700/60 p-4">
              <Field label="Name"><input className="input" value={networkForm.name} onChange={(e) => setNetworkForm({ ...networkForm, name: e.target.value })} /></Field>
              <Field label="CIDR"><input className="input mono" value={networkForm.cidr} onChange={(e) => setNetworkForm({ ...networkForm, cidr: e.target.value })} /></Field>
              <Field label="Region">
                <select className="input" value={networkForm.region} onChange={(e) => setNetworkForm({ ...networkForm, region: e.target.value })}>
                  {["eu-central", "us-east", "us-west", "ap-south"].map((region) => <option key={region}>{region}</option>)}
                </select>
              </Field>
              <button className="btn-primary w-full" onClick={createNetwork} disabled={networkForm.name.length < 2}>
                <Plus className="h-4 w-4" /> Create network
              </button>
            </div>
          )}
        </Panel>

        <Panel title="Subnets" subtitle={selected ? `network #${selected}` : "select a network"} bodyClassName="p-4">
          <div className="space-y-2">
            {(subnets.data ?? []).map((subnet) => (
              <div key={subnet.id} className="rounded-lg border border-surface-700/60 px-3 py-2">
                <p className="text-sm text-slate-200">{subnet.name}</p>
                <p className="mono text-[11px] text-slate-500">{subnet.cidr} · gateway {subnet.gateway ?? "—"}</p>
              </div>
            ))}
            {!subnets.data?.length && <p className="text-xs text-slate-500">No subnets.</p>}
          </div>
          {can("network:manage") && selected && (
            <div className="mt-3 space-y-2 border-t border-surface-700/60 pt-3">
              <Field label="Subnet name"><input className="input" value={subnetForm.name} onChange={(e) => setSubnetForm({ ...subnetForm, name: e.target.value })} /></Field>
              <Field label="CIDR" hint="Must be contained in the parent network."><input className="input mono" value={subnetForm.cidr} onChange={(e) => setSubnetForm({ ...subnetForm, cidr: e.target.value })} /></Field>
              <button className="btn-secondary w-full" onClick={createSubnet} disabled={subnetForm.name.length < 2}>Add subnet</button>
            </div>
          )}
        </Panel>

        <Panel title="IP allocations" bodyClassName="p-0">
          <div className="flex gap-2 border-b border-surface-700/60 p-3">
            <button className="btn-secondary flex-1 py-1 text-xs" onClick={() => allocate("private")} disabled={!can("network:manage")}>Allocate private</button>
            <button className="btn-secondary flex-1 py-1 text-xs" onClick={() => allocate("public")} disabled={!can("network:manage")}>Allocate public</button>
          </div>
          <ul className="max-h-72 divide-y divide-surface-800/70 overflow-y-auto">
            {(allocations.data ?? []).map((allocation) => (
              <li key={allocation.id} className="flex items-center justify-between px-4 py-2">
                <div>
                  <p className="mono text-xs text-slate-200">{allocation.ip_address}</p>
                  <p className="text-[11px] text-slate-500">{allocation.kind} · subnet {allocation.subnet_id}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge value={allocation.kind === "public" ? "attached" : "info"} label={allocation.kind} />
                  {can("network:manage") && (
                    <button className="btn-ghost px-1 py-1 text-rose-300" onClick={() => release(allocation)} title="Release">
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </li>
            ))}
            {(allocations.data ?? []).length === 0 && <li className="p-4"><EmptyState title="No IP allocations" /></li>}
          </ul>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Security groups" bodyClassName="p-0">
          <ul className="divide-y divide-surface-800/70">
            {(groups.data ?? []).map((group) => (
              <li key={group.id} className="px-4 py-3">
                <p className="text-sm text-slate-200">{group.name}</p>
                <p className="text-[11px] text-slate-500">{group.description || "no description"} · {group.rules.length} rule(s)</p>
              </li>
            ))}
            {(groups.data ?? []).length === 0 && <li className="p-4"><EmptyState title="No security groups" /></li>}
          </ul>
          {can("network:manage") && (
            <div className="grid gap-2 border-t border-surface-700/60 p-4 sm:grid-cols-2">
              <Field label="Name"><input className="input" value={groupForm.name} onChange={(e) => setGroupForm({ ...groupForm, name: e.target.value })} /></Field>
              <Field label="Ingress TCP port"><input className="input" type="number" value={groupForm.port} onChange={(e) => setGroupForm({ ...groupForm, port: Number(e.target.value) })} /></Field>
              <div className="sm:col-span-2"><button className="btn-secondary w-full" onClick={createGroup} disabled={groupForm.name.length < 2}>Create security group</button></div>
            </div>
          )}
        </Panel>

        <Panel title="IP address management">
          <div className="space-y-2 text-xs leading-relaxed text-slate-400">
            <p>CIDR blocks are validated with <span className="mono">ipaddress</span>; a subnet must be contained in its parent network and allow usable hosts.</p>
            <p>Allocation picks the lowest free host (excluding the gateway) and relies on a unique constraint on <span className="mono">(subnet_id, ip_address)</span> to reject races.</p>
            <p>Public allocations consume the organization’s public-IP quota and return it on release.</p>
            <Notice>Topology metadata is stored by the control plane; the mock provider does not configure a real network fabric.</Notice>
          </div>
        </Panel>
      </div>
      <p className="mt-3 text-[11px] text-slate-600">Last refresh {formatDate(new Date().toISOString())}</p>
    </div>
  );
}
