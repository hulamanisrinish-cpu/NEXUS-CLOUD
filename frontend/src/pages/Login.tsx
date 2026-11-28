import { useState } from "react";
import { Cable, KeyRound, Layers, ShieldCheck } from "lucide-react";
import { useAuth } from "../auth";
import { ErrorBox, Field, Notice } from "../components/ui";

export default function Login() {
  const { login, register, loading, error } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("owner@acme.dev");
  const [password, setPassword] = useState("NexusDemo123!");
  const [fullName, setFullName] = useState("Avery Owner");
  const [organization, setOrganization] = useState("Acme Cloud Labs");
  const [slug, setSlug] = useState("acme-cloud-labs");
  const [localError, setLocalError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLocalError(null);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register({
          email,
          password,
          full_name: fullName,
          organization_name: organization,
          organization_slug: slug,
        });
      }
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Authentication failed");
    }
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden border-r border-surface-700/60 p-10 lg:flex">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-nexus-500/15 text-nexus-300 ring-1 ring-nexus-500/40">
            <Cable className="h-5 w-5" />
          </div>
          <div>
            <p className="text-lg font-semibold tracking-wide text-white">NEXUS CLOUD</p>
            <p className="text-[11px] uppercase tracking-[0.22em] text-slate-500">
              Multi-tenant infrastructure control plane
            </p>
          </div>
        </div>

        <div className="max-w-xl">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight text-white">
            Virtual machine orchestration with a <span className="text-nexus-300">real scheduler</span>,
            quotas and lifecycle state machine.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-slate-400">
            Provision compute asynchronously, enforce organization quotas with atomic reservations,
            compare placement strategies, reconcile desired state against observed infrastructure,
            and audit every mutation.
          </p>
          <div className="mt-8 grid gap-3 sm:grid-cols-3">
            {[
              { icon: Layers, title: "4 placement strategies", text: "First-fit, best-fit, spread and weighted resource-aware scoring." },
              { icon: ShieldCheck, title: "Tenant isolation", text: "Organization-scoped RBAC, refresh rotation and API keys." },
              { icon: KeyRound, title: "At-least-once jobs", text: "Idempotent provider calls, retries and outbox events." },
            ].map((item) => (
              <div key={item.title} className="rounded-xl border border-surface-700/60 bg-surface-900/50 p-3">
                <item.icon className="h-4 w-4 text-nexus-300" />
                <p className="mt-2 text-xs font-semibold text-slate-200">{item.title}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-500">{item.text}</p>
              </div>
            ))}
          </div>
        </div>

        <p className="text-[11px] text-slate-600">
          Development environment · mock infrastructure provider. Proxmox VE adapter is available but
          unverified against a live cluster.
        </p>
      </section>

      <section className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <div className="mb-6 flex items-center gap-3 lg:hidden">
            <div className="grid h-9 w-9 place-items-center rounded-lg bg-nexus-500/15 text-nexus-300 ring-1 ring-nexus-500/40">
              <Cable className="h-4 w-4" />
            </div>
            <p className="text-base font-semibold text-white">NEXUS CLOUD</p>
          </div>

          <div className="panel p-6">
            <div className="mb-5 flex rounded-lg border border-surface-700/70 bg-surface-950/50 p-1">
              {(["login", "register"] as const).map((value) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setMode(value)}
                  className={`flex-1 rounded-md px-3 py-1.5 text-xs font-semibold capitalize transition ${
                    mode === value ? "bg-nexus-500/15 text-nexus-200" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {value === "login" ? "Sign in" : "Create organization"}
                </button>
              ))}
            </div>

            <form className="space-y-4" onSubmit={submit}>
              {mode === "register" && (
                <Field label="Full name">
                  <input className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
                </Field>
              )}
              <Field label="Email">
                <input
                  className="input"
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </Field>
              <Field label="Password" hint={mode === "register" ? "Minimum 10 characters with upper, lower and digit." : undefined}>
                <input
                  className="input"
                  type="password"
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </Field>
              {mode === "register" && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Organization name">
                    <input className="input" value={organization} onChange={(e) => setOrganization(e.target.value)} required />
                  </Field>
                  <Field label="Slug">
                    <input className="input" value={slug} onChange={(e) => setSlug(e.target.value)} required />
                  </Field>
                </div>
              )}

              {(localError || error) && <ErrorBox message={localError || error || ""} />}

              <button className="btn-primary w-full" type="submit" disabled={loading}>
                {loading ? "Working…" : mode === "login" ? "Sign in to console" : "Create account & organization"}
              </button>
            </form>
          </div>

          {mode === "login" && (
            <div className="mt-4">
              <Notice tone="warn">
                Demo dataset (seeded locally): <span className="mono">owner@acme.dev</span> /{" "}
                <span className="mono">NexusDemo123!</span> · platform admin{" "}
                <span className="mono">admin@nexuscloud.dev</span> /{" "}
                <span className="mono">NexusAdmin123!</span>
              </Notice>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
