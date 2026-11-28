import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  Activity,
  Boxes,
  Cable,
  ClipboardList,
  Cloud,
  Cpu,
  Database,
  Gauge,
  HardDrive,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  Radar,
  ScrollText,
  Server,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "../auth";
import { useApi } from "../hooks";
import { Badge } from "./ui";

const NAV = [
  {
    section: "Overview",
    items: [
      { to: "/", label: "Cloud dashboard", icon: LayoutDashboard, permission: "org:read", end: true },
      { to: "/organization", label: "Organization", icon: Cloud, permission: "org:read" },
    ],
  },
  {
    section: "Compute",
    items: [
      { to: "/vms", label: "Virtual machines", icon: Server, permission: "vm:read" },
      { to: "/vms/new", label: "Create VM", icon: Boxes, permission: "vm:create" },
      { to: "/configurations", label: "Resource configuration", icon: SlidersHorizontal, permission: "vm:read" },
      { to: "/nodes", label: "Compute nodes", icon: Cpu, permission: "node:read" },
      { to: "/scheduler", label: "Placement scheduler", icon: Radar, permission: "vm:read" },
    ],
  },
  {
    section: "Operations",
    items: [
      { to: "/jobs", label: "Provisioning jobs", icon: Activity, permission: "job:read" },
      { to: "/quotas", label: "Quotas & capacity", icon: Gauge, permission: "quota:read" },
      { to: "/reconciliation", label: "Reconciliation", icon: ShieldCheck, permission: "reconcile:read" },
    ],
  },
  {
    section: "Infrastructure",
    items: [
      { to: "/networking", label: "Networking", icon: Network, permission: "network:read" },
      { to: "/storage", label: "Storage", icon: HardDrive, permission: "volume:read" },
      { to: "/health", label: "Health & metrics", icon: Database, permission: "org:read" },
    ],
  },
  {
    section: "Governance",
    items: [
      { to: "/audit", label: "Audit log", icon: ScrollText, permission: "audit:read" },
      { to: "/members", label: "Users & roles", icon: Users, permission: "member:read" },
      { to: "/api-keys", label: "API keys", icon: ClipboardList, permission: "apikey:manage" },
    ],
  },
];

export function Layout() {
  const { me, organizations, activeOrganization, logout, selectOrganization, can } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const health = useApi<{ provider: string; provisioning_mode: string }>("/health", [], 60000);

  return (
    <div className="min-h-screen lg:flex">
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 shrink-0 border-r border-surface-700/60 bg-surface-950/95 backdrop-blur transition-transform lg:static lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-16 items-center justify-between gap-2 border-b border-surface-700/60 px-4">
          <div className="flex items-center gap-2">
            <div className="grid h-8 w-8 place-items-center rounded-lg bg-nexus-500/15 text-nexus-300 ring-1 ring-nexus-500/40">
              <Cable className="h-4 w-4" />
            </div>
            <div>
              <p className="text-sm font-semibold tracking-wide text-white">NEXUS CLOUD</p>
              <p className="text-[10px] uppercase tracking-[0.18em] text-slate-500">Control plane</p>
            </div>
          </div>
          <button className="btn-ghost p-1 lg:hidden" onClick={() => setOpen(false)} aria-label="Close navigation">
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="h-[calc(100vh-4rem)] overflow-y-auto px-3 py-4">
          {NAV.map((group) => {
            const items = group.items.filter((item) => can(item.permission));
            if (items.length === 0) return null;
            return (
              <div key={group.section} className="mb-5">
                <p className="px-2 pb-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-600">
                  {group.section}
                </p>
                <ul className="space-y-0.5">
                  {items.map((item) => (
                    <li key={item.to}>
                      <NavLink
                        to={item.to}
                        end={item.end}
                        onClick={() => setOpen(false)}
                        className={({ isActive }) =>
                          `flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition ${
                            isActive
                              ? "bg-nexus-500/10 text-nexus-200 ring-1 ring-inset ring-nexus-500/25"
                              : "text-slate-400 hover:bg-surface-800/70 hover:text-slate-200"
                          }`
                        }
                      >
                        <item.icon className="h-4 w-4" />
                        {item.label}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
          <div className="mt-6 rounded-lg border border-surface-700/60 bg-surface-900/60 p-3 text-[11px] text-slate-500">
            <p className="font-semibold text-slate-300">Provider</p>
            <p className="mt-1">
              {health.data?.provider === "mock"
                ? "Mock provider · simulated infrastructure"
                : health.data?.provider ?? "checking…"}
            </p>
            <p className="mt-1">Workers: {health.data?.provisioning_mode ?? "—"}</p>
          </div>
        </nav>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-surface-700/60 bg-surface-950/85 px-4 backdrop-blur lg:px-6">
          <div className="flex items-center gap-3">
            <button className="btn-ghost p-2 lg:hidden" onClick={() => setOpen(true)} aria-label="Open navigation">
              <Menu className="h-5 w-5" />
            </button>
            <div className="hidden items-center gap-2 text-xs text-slate-500 md:flex">
              <Network className="h-3.5 w-3.5" />
              <span className="mono">{location.pathname}</span>
            </div>
          </div>
          <div className="flex items-center gap-3">
            {organizations.length > 0 && (
              <label className="flex items-center gap-2 text-xs text-slate-400">
                <span className="hidden sm:inline">Organization</span>
                <select
                  className="input w-44 py-1.5 text-xs"
                  value={activeOrganization?.id ?? ""}
                  onChange={(event) => selectOrganization(Number(event.target.value))}
                >
                  {organizations.map((org) => (
                    <option key={org.id} value={org.id}>
                      {org.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {me?.role && <Badge value={me.role === "super_admin" ? "success" : "info"} label={me.role.replace(/_/g, " ")} />}
            <div className="hidden text-right sm:block">
              <p className="text-xs font-medium text-slate-200">{me?.full_name || me?.email}</p>
              <p className="text-[11px] text-slate-500">{me?.email}</p>
            </div>
            <button className="btn-ghost p-2" onClick={() => void logout()} aria-label="Sign out" title="Sign out">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1500px] px-4 py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
