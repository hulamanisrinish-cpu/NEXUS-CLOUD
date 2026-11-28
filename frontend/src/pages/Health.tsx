import { useEffect, useState } from "react";
import { Activity, Database, Radio, ServerCog } from "lucide-react";
import { api } from "../api";
import { useApi } from "../hooks";
import { Badge, ErrorBox, Notice, PageHeader, Panel, Spinner } from "../components/ui";

interface ReadyResponse {
  status: string;
  checks: Record<string, unknown>;
}

interface DependencyResponse {
  database: { ok: boolean };
  provider: { name: string; ok: boolean; simulated: boolean };
  provisioning_mode: string;
}

export default function Health() {
  const [liveness, setLiveness] = useState<Record<string, unknown> | null>(null);
  const [readiness, setReadiness] = useState<ReadyResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const dependencies = useApi<DependencyResponse>("/health/dependencies", [], 20000);

  useEffect(() => {
    const load = async () => {
      try {
        const [health, ready] = await Promise.all([
          fetch("/health").then((response) => response.json()),
          fetch("/ready").then((response) => response.json()),
        ]);
        setLiveness(health);
        setReadiness(ready);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Health probe failed");
      }
    };
    void load();
    const timer = window.setInterval(load, 20000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div>
      <PageHeader
        title="Infrastructure health"
        description="Liveness, readiness and dependency probes. Metrics are exposed at /metrics in Prometheus text format."
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Liveness" subtitle="/health" actions={<Activity className="h-4 w-4 text-emerald-300" />}>
          {liveness ? (
            <div className="space-y-1 text-xs text-slate-400">
              {Object.entries(liveness).map(([key, value]) => (
                <div key={key} className="flex justify-between gap-2">
                  <span>{key}</span>
                  <span className="mono text-slate-200">{String(value)}</span>
                </div>
              ))}
            </div>
          ) : <Spinner label="Probing" />}
        </Panel>

        <Panel title="Readiness" subtitle="/ready" actions={<Database className="h-4 w-4 text-nexus-300" />}>
          {readiness ? (
            <div className="space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">overall</span>
                <Badge value={readiness.status === "ready" ? "success" : "warning"} label={readiness.status} />
              </div>
              {Object.entries(readiness.checks).map(([key, value]) => (
                <div key={key} className="flex items-center justify-between gap-2">
                  <span className="text-slate-400">{key.replace(/_/g, " ")}</span>
                  <span className="mono text-slate-200">{JSON.stringify(value)}</span>
                </div>
              ))}
            </div>
          ) : <Spinner label="Checking readiness" />}
        </Panel>

        <Panel title="Dependencies" subtitle="/api/v1/health/dependencies" actions={<ServerCog className="h-4 w-4 text-sky-300" />}>
          {dependencies.data ? (
            <div className="space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">database</span>
                <Badge value={dependencies.data.database.ok ? "success" : "failed"} label={dependencies.data.database.ok ? "reachable" : "unreachable"} />
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">provider ({dependencies.data.provider.name})</span>
                <Badge value={dependencies.data.provider.ok ? "success" : "failed"} />
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">workers</span>
                <span className="mono text-slate-200">{dependencies.data.provisioning_mode}</span>
              </div>
              {dependencies.data.provider.simulated && (
                <Notice tone="warn">The mock provider reports simulated state only; no physical host is contacted.</Notice>
              )}
            </div>
          ) : <Spinner label="Checking dependencies" />}
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Prometheus metrics" actions={<Radio className="h-4 w-4 text-amber-300" />}>
          <div className="space-y-2 text-xs leading-relaxed text-slate-400">
            <p>Request count and latency, error rate, provisioning job counts and durations, retries, queue depth, scheduler latency and score, quota reservations, VM state gauges, provider request latency and reconciliation issues.</p>
            <a className="link" href="/metrics" target="_blank" rel="noreferrer">Open /metrics</a>
          </div>
        </Panel>
        <Panel title="Correlation">
          <div className="space-y-2 text-xs leading-relaxed text-slate-400">
            <p>Every response carries <span className="mono">X-Request-ID</span> (honouring an incoming value) and structured logs include request, trace, user and organization identifiers.</p>
            <p>W3C <span className="mono">traceparent</span> is parsed for trace correlation; OTLP export activates when tracing is enabled and a collector endpoint is set.</p>
          </div>
        </Panel>
      </div>
    </div>
  );
}
