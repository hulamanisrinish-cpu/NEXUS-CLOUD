import { useState } from "react";
import { Radar, Scale } from "lucide-react";
import { api } from "../api";
import type { SchedulerComparison } from "../types";
import { ErrorBox, Field, Notice, PageHeader, Panel, Progress } from "../components/ui";

const STRATEGY_HELP: Record<string, string> = {
  first_fit: "First feasible node by id. Cheapest to compute; fills nodes unevely.",
  best_fit: "Minimises remaining headroom after placement to reduce fragmentation.",
  spread: "Chooses the feasible node with the lowest current utilisation.",
  resource_aware: "Weighted free CPU/RAM/disk after placement minus a load penalty.",
};

export default function Scheduler() {
  const [form, setForm] = useState({ vcpu: 4, memory_mb: 8192, disk_gb: 80, region: "eu-central", availability_zone: "az-1" });
  const [result, setResult] = useState<SchedulerComparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const preview = async () => {
    setBusy(true);
    setError(null);
    try {
      const comparison = await api<SchedulerComparison>("/scheduler/preview", { method: "POST", body: form });
      setResult(comparison);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Placement scheduler"
        description="Compare all four placement strategies against the live node inventory. Nothing is reserved by a preview."
        actions={<button className="btn-primary" onClick={preview} disabled={busy}><Radar className="h-4 w-4" />{busy ? "Evaluating…" : "Run comparison"}</button>}
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}

      <div className="grid gap-4 lg:grid-cols-4">
        <Panel title="Request" className="lg:col-span-1">
          <div className="space-y-2">
            <Field label="vCPU"><input className="input" type="number" min={1} value={form.vcpu} onChange={(e) => setForm({ ...form, vcpu: Number(e.target.value) })} /></Field>
            <Field label="Memory (MB)"><input className="input" type="number" min={512} step={256} value={form.memory_mb} onChange={(e) => setForm({ ...form, memory_mb: Number(e.target.value) })} /></Field>
            <Field label="Disk (GB)"><input className="input" type="number" min={10} value={form.disk_gb} onChange={(e) => setForm({ ...form, disk_gb: Number(e.target.value) })} /></Field>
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
          </div>
        </Panel>

        <Panel title="Strategy comparison" className="lg:col-span-3" bodyClassName="p-0">
          {!result ? (
            <div className="p-4 text-xs text-slate-500">Run a comparison to see each strategy&apos;s selected node, score and rejected candidates.</div>
          ) : (
            <div className="divide-y divide-surface-800/70">
              {result.decisions.map((decision) => (
                <div key={decision.strategy} className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="mono text-xs font-semibold text-nexus-200">{decision.strategy}</span>
                    {decision.strategy === result.recommendation && (
                      <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-300">recommended</span>
                    )}
                    <span className="ml-auto text-[11px] text-slate-500">
                      {decision.feasible_nodes}/{decision.evaluated_nodes} feasible · {decision.latency_ms} ms
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">{STRATEGY_HELP[decision.strategy]}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
                    <span className="text-slate-300">
                      selected: <span className="text-white">{decision.selected_node_name ?? "no capacity"}</span>
                    </span>
                    {decision.score !== null && (
                      <span className="mono text-slate-400">score {decision.score.toFixed(3)}</span>
                    )}
                  </div>
                  <div className="mt-2 grid gap-1 sm:grid-cols-2">
                    {decision.candidates.map((candidate) => (
                      <div key={candidate.node_id} className="flex items-center justify-between rounded border border-surface-700/50 px-2 py-1 text-[11px]">
                        <span className={candidate.feasible ? "text-slate-300" : "text-slate-500"}>{candidate.node_name}</span>
                        <span className="mono text-slate-500">
                          {candidate.feasible ? candidate.score.toFixed(3) : candidate.reason}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Scoring model" actions={<Scale className="h-4 w-4 text-nexus-300" />}>
          <div className="space-y-2 text-xs leading-relaxed text-slate-400">
            <p><span className="mono">score = 0.35·freeCPU + 0.35·freeRAM + 0.15·freeDisk − 0.15·load</span></p>
            <p>Weights are configurable (<span className="mono">SCHEDULER_WEIGHT_*</span>). Free ratios are computed after the requested resources are subtracted.</p>
            <Progress label="Current default weighting" value={85} max={100} suffix=" / 100 (CPU+RAM)" compact />
          </div>
        </Panel>
        <Panel title="Hard constraints">
          <ul className="space-y-1.5 text-xs text-slate-400">
            <li>· node must be <span className="mono">online</span> and schedulable</li>
            <li>· region must match exactly; availability zone when specified</li>
            <li>· free vCPU/RAM/disk after placement must fit (oversubscription off by default)</li>
            <li>· anti-affinity tags exclude nodes hosting matching workloads</li>
            <li>· reservation is re-checked atomically during placement</li>
          </ul>
          <div className="mt-3"><Notice>Latency shown is scheduler execution time only — not VM provisioning time.</Notice></div>
        </Panel>
      </div>
    </div>
  );
}
