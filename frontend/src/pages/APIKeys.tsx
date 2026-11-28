import { useState } from "react";
import { Copy, KeyRound, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { APIKey } from "../types";
import { Badge, EmptyState, ErrorBox, Field, Modal, Notice, PageHeader, Panel } from "../components/ui";

const SCOPES = [
  "vm:read",
  "vm:create",
  "vm:power",
  "vm:delete",
  "job:read",
  "network:read",
  "volume:read",
  "quota:read",
  "audit:read",
];

export default function APIKeys() {
  const { activeOrganization } = useAuth();
  const orgId = activeOrganization?.id;
  const keys = useApi<APIKey[]>(orgId ? `/organizations/${orgId}/api-keys` : null);
  const [form, setForm] = useState({ name: "", expires_in_days: 90 });
  const [scopes, setScopes] = useState<string[]>(["vm:read", "job:read"]);
  const [created, setCreated] = useState<APIKey | null>(null);
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    if (!orgId) return;
    setError(null);
    try {
      const key = await api<APIKey>(`/organizations/${orgId}/api-keys`, {
        method: "POST",
        body: { name: form.name, scopes, expires_in_days: Number(form.expires_in_days) || undefined },
      });
      setCreated(key);
      keys.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create API key");
    }
  };

  const revoke = async (key: APIKey) => {
    if (!orgId || !window.confirm(`Revoke ${key.name}?`)) return;
    setError(null);
    try {
      await api(`/organizations/${orgId}/api-keys/${key.id}`, { method: "DELETE" });
      keys.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Revoke failed");
    }
  };

  return (
    <div>
      <PageHeader
        title="API keys"
        description="Organization-scoped machine credentials. The plaintext key is shown once; only a keyed hash and a lookup prefix are stored."
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Keys" className="xl:col-span-2" bodyClassName="p-0">
          {(keys.data ?? []).length === 0 ? (
            <div className="p-4"><EmptyState title="No API keys" hint="Create one for automation or CI." /></div>
          ) : (
            <table className="w-full min-w-[640px]">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-2">Name</th>
                  <th className="px-4 py-2">Prefix</th>
                  <th className="px-4 py-2">Scopes</th>
                  <th className="px-4 py-2">Expires</th>
                  <th className="px-4 py-2">Last used</th>
                  <th className="px-4 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {keys.data?.map((key) => (
                  <tr key={key.id}>
                    <td className="table-cell">
                      <p className="text-slate-200">{key.name}</p>
                      {key.revoked_at && <Badge value="failed" label="revoked" />}
                    </td>
                    <td className="table-cell mono text-slate-400">{key.prefix}</td>
                    <td className="table-cell">
                      <div className="flex flex-wrap gap-1">
                        {key.scopes.length === 0 ? <span className="text-[11px] text-slate-500">inherits role</span> : key.scopes.map((scope) => (
                          <span key={scope} className="rounded border border-surface-600 px-1.5 py-0.5 mono text-[10px] text-slate-400">{scope}</span>
                        ))}
                      </div>
                    </td>
                    <td className="table-cell text-slate-400">{key.expires_at ? formatDate(key.expires_at) : "never"}</td>
                    <td className="table-cell text-slate-400">{key.last_used_at ? formatDate(key.last_used_at) : "—"}</td>
                    <td className="table-cell text-right">
                      {!key.revoked_at && (
                        <button className="btn-ghost px-2 py-1 text-rose-300" onClick={() => revoke(key)} title="Revoke">
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>

        <Panel title="Create key">
          <div className="space-y-2">
            <Field label="Name"><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Expires in (days)"><input className="input" type="number" min={1} max={365} value={form.expires_in_days} onChange={(e) => setForm({ ...form, expires_in_days: Number(e.target.value) })} /></Field>
            <div>
              <p className="label">Scopes</p>
              <div className="grid grid-cols-2 gap-1.5">
                {SCOPES.map((scope) => (
                  <label key={scope} className="flex items-center gap-2 text-[11px] text-slate-400">
                    <input
                      type="checkbox"
                      className="h-3.5 w-3.5 rounded border-surface-600 bg-surface-900"
                      checked={scopes.includes(scope)}
                      onChange={(event) =>
                        setScopes(event.target.checked ? [...scopes, scope] : scopes.filter((value) => value !== scope))
                      }
                    />
                    <span className="mono">{scope}</span>
                  </label>
                ))}
              </div>
            </div>
            <button className="btn-primary w-full" onClick={create} disabled={form.name.length < 2}>
              <KeyRound className="h-4 w-4" /> Create API key
            </button>
          </div>
        </Panel>
      </div>

      <div className="mt-4">
        <Notice>
          Use keys with <span className="mono">X-API-Key</span>; effective permissions are the intersection of the
          key&apos;s scopes and the owner&apos;s role. Keys are bound to this organization and cannot be used cross-tenant.
        </Notice>
      </div>

      <Modal open={Boolean(created)} title="API key created" onClose={() => setCreated(null)}>
        <div className="space-y-3">
          <Notice tone="warn">Copy the key now — it will not be shown again.</Notice>
          <div className="flex items-center gap-2 rounded-lg border border-surface-600 bg-surface-950/70 px-3 py-2">
            <code className="mono flex-1 break-all text-xs text-nexus-200">{created?.key}</code>
            <button className="btn-ghost px-2 py-1" onClick={() => navigator.clipboard.writeText(created?.key ?? "")} title="Copy">
              <Copy className="h-4 w-4" />
            </button>
          </div>
          <div className="flex justify-end">
            <button className="btn-primary" onClick={() => setCreated(null)}>Done</button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
