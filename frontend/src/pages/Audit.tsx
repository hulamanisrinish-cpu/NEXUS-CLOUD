import { useState } from "react";
import { api, query } from "../api";
import { useApi, formatDate } from "../hooks";
import type { AuditEvent, Page } from "../types";
import { Badge, EmptyState, ErrorBox, Field, PageHeader, Panel, Pagination, Spinner } from "../components/ui";

export default function Audit() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const [outcome, setOutcome] = useState("");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<number | null>(null);

  const events = useApi<Page<AuditEvent>>(
    `/audit-events${query({ page, page_size: 25, action, outcome, search })}`,
    [page, action, outcome, search],
  );
  const actions = useApi<string[]>("/audit-events/actions");

  return (
    <div>
      <PageHeader
        title="Audit log"
        description="Organization-scoped, append-only record of authentication and infrastructure mutations. Audit rows commit in the same transaction as the change they describe."
      />

      <Panel bodyClassName="p-0">
        <div className="grid gap-2 border-b border-surface-700/60 p-3 sm:grid-cols-4">
          <Field label="Search">
            <input className="input" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="action or resource" />
          </Field>
          <Field label="Action">
            <select className="input" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }}>
              <option value="">All actions</option>
              {(actions.data ?? []).map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </Field>
          <Field label="Outcome">
            <select className="input" value={outcome} onChange={(e) => { setOutcome(e.target.value); setPage(1); }}>
              <option value="">All outcomes</option>
              {["success", "failure", "denied"].map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </Field>
          <div className="flex items-end text-[11px] text-slate-500">
            {events.data ? `${events.data.meta.total} events` : "loading…"}
          </div>
        </div>

        {events.loading && !events.data ? (
          <div className="p-4"><Spinner /></div>
        ) : events.error ? (
          <div className="p-4"><ErrorBox message={events.error} /></div>
        ) : (events.data?.items.length ?? 0) === 0 ? (
          <div className="p-4"><EmptyState title="No audit events match the filters" /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px]">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-2">When</th>
                  <th className="px-4 py-2">Action</th>
                  <th className="px-4 py-2">Resource</th>
                  <th className="px-4 py-2">Actor</th>
                  <th className="px-4 py-2">Outcome</th>
                  <th className="px-4 py-2">Request</th>
                </tr>
              </thead>
              <tbody>
                {(events.data?.items ?? []).map((event) => (
                  <>
                    <tr
                      key={event.id}
                      className="cursor-pointer hover:bg-surface-800/40"
                      onClick={() => setExpanded(expanded === event.id ? null : event.id)}
                    >
                      <td className="table-cell whitespace-nowrap text-slate-400">{formatDate(event.created_at)}</td>
                      <td className="table-cell text-slate-200">{event.action}</td>
                      <td className="table-cell text-slate-400">{event.resource_type}{event.resource_id ? ` · ${event.resource_id}` : ""}</td>
                      <td className="table-cell text-slate-400">{event.actor_user_id ?? "system"}</td>
                      <td className="table-cell"><Badge value={event.outcome} /></td>
                      <td className="table-cell mono text-[11px] text-slate-500">{event.request_id ?? "—"}</td>
                    </tr>
                    {expanded === event.id && (
                      <tr key={`${event.id}-details`}>
                        <td colSpan={6} className="border-b border-surface-800/70 bg-surface-950/60 px-4 py-3">
                          <pre className="mono overflow-x-auto whitespace-pre-wrap text-[11px] text-slate-400">
{JSON.stringify({ ip_address: event.ip_address, details: event.details }, null, 2)}
                          </pre>
                        </td>
                      </tr>
                    )}
                  </>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="px-4 pb-3"><Pagination meta={events.data?.meta} onPage={setPage} /></div>
      </Panel>
    </div>
  );
}
