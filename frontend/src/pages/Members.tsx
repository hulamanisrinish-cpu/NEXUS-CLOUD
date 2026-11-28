import { useState } from "react";
import { UserPlus, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApi, formatDate } from "../hooks";
import { useAuth } from "../auth";
import type { Member, Role } from "../types";
import { Badge, ErrorBox, Field, Notice, PageHeader, Panel } from "../components/ui";

export default function Members() {
  const { activeOrganization, can, me } = useAuth();
  const orgId = activeOrganization?.id;
  const members = useApi<Member[]>(orgId ? `/organizations/${orgId}/members` : null);
  const roles = useApi<Role[]>(orgId ? `/organizations/${orgId}/roles` : null);
  const [invite, setInvite] = useState({ email: "", role: "viewer" });
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const fail = (err: unknown, fallback: string) => setError(err instanceof Error ? err.message : fallback);

  const add = async () => {
    if (!orgId) return;
    setError(null); setMessage(null);
    try {
      await api(`/organizations/${orgId}/members`, { method: "POST", body: invite });
      setMessage(`${invite.email} added as ${invite.role}`);
      setInvite({ email: "", role: "viewer" });
      members.reload();
    } catch (err) { fail(err, "Could not add member"); }
  };

  const changeRole = async (member: Member, role: string) => {
    if (!orgId) return;
    setError(null);
    try {
      await api(`/organizations/${orgId}/members/${member.id}`, { method: "PATCH", body: { role } });
      members.reload();
      setMessage(`${member.email} is now ${role}`);
    } catch (err) { fail(err, "Role change failed"); }
  };

  const remove = async (member: Member) => {
    if (!orgId || !window.confirm(`Remove ${member.email} from the organization?`)) return;
    setError(null);
    try {
      await api(`/organizations/${orgId}/members/${member.id}`, { method: "DELETE" });
      members.reload();
    } catch (err) { fail(err, "Remove failed"); }
  };

  return (
    <div>
      <PageHeader
        title="Users & roles"
        description="Organization-scoped membership. Roles map to explicit permission keys; object-level authorization is enforced in the service layer."
      />
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {message && <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{message}</div>}

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Members" className="xl:col-span-2" bodyClassName="p-0">
          <table className="w-full min-w-[640px]">
            <thead className="table-head">
              <tr>
                <th className="px-4 py-2">User</th>
                <th className="px-4 py-2">Role</th>
                <th className="px-4 py-2">Joined</th>
                <th className="px-4 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {(members.data ?? []).map((member) => (
                <tr key={member.id}>
                  <td className="table-cell">
                    <p className="text-slate-200">{member.full_name || member.email}</p>
                    <p className="text-[11px] text-slate-500">{member.email}{member.user_id === me?.id ? " · you" : ""}</p>
                  </td>
                  <td className="table-cell">
                    {can("member:manage") ? (
                      <select
                        className="input max-w-44 py-1 text-xs"
                        value={member.role}
                        onChange={(event) => changeRole(member, event.target.value)}
                      >
                        {["org_owner", "org_admin", "infra_operator", "viewer"].map((role) => (
                          <option key={role} value={role}>{role}</option>
                        ))}
                      </select>
                    ) : (
                      <Badge value="info" label={member.role} />
                    )}
                  </td>
                  <td className="table-cell text-slate-400">{formatDate(member.created_at)}</td>
                  <td className="table-cell text-right">
                    {can("member:manage") && (
                      <button className="btn-ghost px-2 py-1 text-rose-300" onClick={() => remove(member)} title="Remove">
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {(members.data ?? []).length === 0 && <tr><td className="table-cell text-slate-500" colSpan={4}>No members.</td></tr>}
            </tbody>
          </table>
        </Panel>

        <div className="space-y-4">
          {can("member:manage") && (
            <Panel title="Add member">
              <div className="space-y-2">
                <Field label="Registered email" hint="The user must already have an account.">
                  <input className="input" type="email" value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} />
                </Field>
                <Field label="Role">
                  <select className="input" value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })}>
                    {(roles.data ?? []).map((role) => <option key={role.key} value={role.key}>{role.name}</option>)}
                  </select>
                </Field>
                <button className="btn-primary w-full" onClick={add} disabled={!invite.email.includes("@")}>
                  <UserPlus className="h-4 w-4" /> Add to organization
                </button>
              </div>
            </Panel>
          )}
          <Panel title="Role catalogue" bodyClassName="p-0">
            <ul className="divide-y divide-surface-800/70">
              {(roles.data ?? []).map((role) => (
                <li key={role.key} className="px-4 py-3">
                  <p className="text-sm text-slate-200">{role.name}</p>
                  <p className="text-[11px] text-slate-500">{role.description}</p>
                  <p className="mono mt-1 text-[10px] text-slate-600">{role.permissions.length} permissions</p>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>

      <div className="mt-4">
        <Notice>
          Organization owners cannot be removed when they are the last owner, and no tenant role may grant the platform
          <span className="mono"> super_admin</span> role.
        </Notice>
      </div>
    </div>
  );
}
