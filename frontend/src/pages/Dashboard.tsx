import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowUpRight, CircleDot, Cpu, Server, TriangleAlert } from "lucide-react";
import { useApi, formatDate, timeAgo } from "../hooks";
import type { DashboardSummary, Node } from "../types";
import { Badge, EmptyState, ErrorBox, PageHeader, Panel, Progress, Spinner, Stat } from "../components/ui";

const VM_COLORS: Record<string, string> = {
  running: "#34d399",
  provisioning: "#fbbf24",
  queued: "#38bdf8",
  stopped: "#94a3b8",
  failed: "#fb7185",
};

export default function Dashboard() {
  const { data, loading, error } = useApi<DashboardSummary>("/dashboard/summary", [], 15000);
  const nodes = useApi<Node[]>("/compute-nodes", [], 15000);

  if (loading && !data) return <Spinner label="Loading cloud overview" />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return <EmptyState title="No organization data yet" />;

  const vmRows = Object.entries(data.vms).map(([status, count]) => ({ status, count }));
  const activeVms = data.vms.running + data.vms.provisioning + data.vms.queued;
  const totalVms = Object.values(data.vms).reduce((sum, value) => sum + value, 0);
  const cpuPercent =
    data.capacity.total_vcpu > 0
      ? Math.round((data.capacity.reserved_vcpu / data.capacity.total_vcpu) * 100)
      : 0;
  const memPercent =
    data.capacity.total_memory_mb > 0
      ? Math.round((data.capacity.reserved_memory_mb / data.capacity.total_memory_mb) * 100)
      : 0;

  return (
    <div>
      <PageHeader
        title="Cloud overview"
        description="Live control-plane state for the selected organization: virtual machines, provisioning queue, reserved capacity and recent audit activity."
        actions={
          <Link to="/vms/new" className="btn-primary">
            <Server className="h-4 w-4" /> Provision VM
          </Link>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Virtual machines" value={totalVms} hint={`${activeVms} active or transitioning`} />
        <Stat
          label="Provisioning queue"
          value={data.jobs.queued + data.jobs.running}
          hint={`${data.jobs.failed} failed job(s) retained for inspection`}
          tone={data.jobs.failed > 0 ? "warn" : "default"}
        />
        <Stat
          label="Reserved vCPU"
          value={`${data.capacity.reserved_vcpu} / ${data.capacity.total_vcpu}`}
          hint={`${cpuPercent}% of platform capacity`}
          tone={cpuPercent >= 85 ? "bad" : cpuPercent >= 65 ? "warn" : "good"}
        />
        <Stat
          label="Reconciliation issues"
          value={data.reconciliation_open_issues}
          hint="Unresolved discrepancies between desired and observed state"
          tone={data.reconciliation_open_issues > 0 ? "warn" : "good"}
        />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel
          title="VM lifecycle distribution"
          subtitle="Counts by current state"
          className="xl:col-span-2"
          bodyClassName="h-64 p-4"
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={vmRows} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid stroke="#1c2a45" strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="status" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "#64748b", fontSize: 11 }} axisLine={false} tickLine={false} allowDecimals={false} />
              <Tooltip
                contentStyle={{ background: "#0b1220", border: "1px solid #27395c", borderRadius: 8, fontSize: 12 }}
                labelStyle={{ color: "#e2e8f0" }}
              />
              <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                {vmRows.map((row) => (
                  <Cell key={row.status} fill={VM_COLORS[row.status] ?? "#0891b2"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="Capacity" subtitle="Reserved across compute nodes">
          <div className="space-y-4">
            <Progress
              label="vCPU"
              value={data.capacity.reserved_vcpu}
              max={data.capacity.total_vcpu}
              suffix={` / ${data.capacity.total_vcpu} cores`}
            />
            <Progress
              label="Memory"
              value={Math.round(data.capacity.reserved_memory_mb / 1024)}
              max={Math.round(data.capacity.total_memory_mb / 1024)}
              suffix={` / ${Math.round(data.capacity.total_memory_mb / 1024)} GB`}
            />
            <Progress
              label="Storage"
              value={data.capacity.reserved_storage_gb}
              max={data.capacity.total_storage_gb}
              suffix={` / ${data.capacity.total_storage_gb} GB`}
            />
            <div className="flex items-center justify-between border-t border-surface-700/60 pt-3 text-xs text-slate-400">
              <span>{data.capacity.online} / {data.capacity.nodes} nodes online</span>
              <span className="mono">mem {memPercent}%</span>
            </div>
          </div>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel title="Quota utilisation" subtitle="Organization limits (atomic reservations)" className="xl:col-span-1">
          <div className="space-y-3">
            {data.quota.map((item) => (
              <Progress
                key={item.resource}
                label={item.resource}
                value={item.used}
                max={item.limit}
                suffix={` / ${item.limit}`}
                compact
              />
            ))}
          </div>
        </Panel>

        <Panel
          title="Compute node utilisation"
          subtitle="Reserved capacity per scheduler target"
          className="xl:col-span-2"
          bodyClassName="p-0"
        >
          <div className="divide-y divide-surface-800/70">
            {(nodes.data ?? []).map((node) => (
              <div key={node.id} className="flex flex-wrap items-center gap-4 px-4 py-3">
                <div className="min-w-36">
                  <p className="text-sm font-medium text-slate-200">{node.name}</p>
                  <p className="text-[11px] text-slate-500">
                    {node.region} · {node.availability_zone}
                  </p>
                </div>
                <div className="min-w-24">
                  <Badge value={node.status} />
                </div>
                <div className="flex-1">
                  <Progress
                    value={node.reserved_vcpu}
                    max={node.total_vcpu}
                    suffix={` / ${node.total_vcpu} vCPU`}
                    compact
                  />
                </div>
                <div className="flex-1">
                  <Progress
                    value={Math.round(node.reserved_memory_mb / 1024)}
                    max={Math.round(node.total_memory_mb / 1024)}
                    suffix={` / ${Math.round(node.total_memory_mb / 1024)} GB`}
                    compact
                  />
                </div>
                <span className="mono w-14 text-right text-slate-400">
                  {Math.round(node.utilization * 100)}%
                </span>
              </div>
            ))}
            {(nodes.data ?? []).length === 0 && (
              <div className="p-4">
                <EmptyState title="No compute nodes registered" hint="A platform administrator must register capacity first." />
              </div>
            )}
          </div>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Panel
          title="Recent audit trail"
          subtitle="Every mutation is recorded in the caller's transaction"
          actions={
            <Link to="/audit" className="link flex items-center gap-1 text-xs">
              Open audit log <ArrowUpRight className="h-3 w-3" />
            </Link>
          }
          bodyClassName="p-0"
        >
          <ul className="divide-y divide-surface-800/70">
            {data.recent_audit.map((event) => (
              <li key={event.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-sm text-slate-200">{event.action}</p>
                  <p className="text-[11px] text-slate-500">
                    {event.resource_type}
                    {event.resource_id ? ` · ${event.resource_id}` : ""} · {formatDate(event.created_at)}
                  </p>
                </div>
                <Badge value={event.outcome} />
              </li>
            ))}
            {data.recent_audit.length === 0 && (
              <li className="p-4">
                <EmptyState title="No audit events yet" />
              </li>
            )}
          </ul>
        </Panel>

        <Panel title="Operations health" subtitle="Signals the control plane cares about">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-surface-700/60 bg-surface-950/40 p-3">
              <Cpu className="h-4 w-4 text-nexus-300" />
              <p className="mt-2 text-xs font-semibold text-slate-200">Scheduler</p>
              <p className="mt-1 text-[11px] text-slate-500">
                {data.capacity.total_vcpu} vCPU, {data.capacity.total_storage_gb} GB storage across{" "}
                {data.capacity.nodes} nodes.
              </p>
            </div>
            <div className="rounded-lg border border-surface-700/60 bg-surface-950/40 p-3">
              <CircleDot className="h-4 w-4 text-emerald-300" />
              <p className="mt-2 text-xs font-semibold text-slate-200">Reservations</p>
              <p className="mt-1 text-[11px] text-slate-500">
                {data.reservations.held ?? 0} held · {data.reservations.committed ?? 0} committed ·{" "}
                {data.reservations.released ?? 0} released
              </p>
            </div>
            <div className="rounded-lg border border-surface-700/60 bg-surface-950/40 p-3">
              <TriangleAlert className="h-4 w-4 text-amber-300" />
              <p className="mt-2 text-xs font-semibold text-slate-200">Failed jobs</p>
              <p className="mt-1 text-[11px] text-slate-500">
                {data.jobs.failed} failed · {data.jobs.succeeded} succeeded
              </p>
            </div>
            <div className="rounded-lg border border-surface-700/60 bg-surface-950/40 p-3">
              <Server className="h-4 w-4 text-sky-300" />
              <p className="mt-2 text-xs font-semibold text-slate-200">Last activity</p>
              <p className="mt-1 text-[11px] text-slate-500">
                {data.recent_audit[0] ? timeAgo(data.recent_audit[0].created_at) : "—"}
              </p>
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}
