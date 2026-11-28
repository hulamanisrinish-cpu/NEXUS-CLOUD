import type { ReactNode } from "react";
import { AlertTriangle, Loader2, X } from "lucide-react";
import type { PageMeta } from "../types";

const STATUS_TONES: Record<string, string> = {
  running: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  online: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  succeeded: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  available: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  success: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  stopped: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  idle: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  queued: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  requested: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  provisioning: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  running_job: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  stopping: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  restarting: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  maintenance: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  deleting: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  attached: "bg-nexus-500/15 text-nexus-300 border-nexus-500/30",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  error: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  cancelled: "bg-slate-500/15 text-slate-400 border-slate-500/30",
  offline: "bg-slate-600/20 text-slate-400 border-slate-600/40",
  deleted: "bg-slate-600/20 text-slate-500 border-slate-700",
  warning: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  critical: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  info: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  denied: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  failure: "bg-amber-500/15 text-amber-300 border-amber-500/30",
};

export function Badge({ value, label }: { value: string; label?: string }) {
  const tone = STATUS_TONES[value] ?? "bg-surface-700/40 text-slate-300 border-surface-600";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold capitalize ${tone}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {label ?? value.replace(/_/g, " ")}
    </span>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = "",
  bodyClassName = "p-4",
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      {(title || actions) && (
        <header className="panel-header">
          <div>
            {title && <h2 className="text-sm font-semibold text-white">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: "default" | "good" | "warn" | "bad";
}) {
  const tones = {
    default: "text-white",
    good: "text-emerald-300",
    warn: "text-amber-300",
    bad: "text-rose-300",
  };
  return (
    <div className="panel px-4 py-4">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">{label}</p>
      <p className={`mt-2 text-2xl font-semibold tabular-nums ${tones[tone]}`}>{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

export function Progress({
  value,
  max,
  label,
  suffix,
  compact,
}: {
  value: number;
  max: number;
  label?: string;
  suffix?: string;
  compact?: boolean;
}) {
  const percent = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  const tone = percent >= 90 ? "bg-rose-500" : percent >= 70 ? "bg-amber-400" : "bg-nexus-500";
  return (
    <div>
      {label && (
        <div className="mb-1.5 flex items-baseline justify-between gap-2 text-xs">
          <span className="text-slate-300">{label}</span>
          <span className="tabular-nums text-slate-400">
            {value}
            {suffix ?? ` / ${max}`}
          </span>
        </div>
      )}
      <div className={`${compact ? "h-1.5" : "h-2"} overflow-hidden rounded-full bg-surface-700/70`}>
        <div className={`h-full rounded-full ${tone} transition-all`} style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-8 text-sm text-slate-400">
      <Loader2 className="h-4 w-4 animate-spin text-nexus-400" />
      {label}…
    </div>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{message}</span>
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-dashed border-surface-600/70 px-6 py-10 text-center">
      <p className="text-sm font-medium text-slate-300">{title}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-slate-500">{hint}</span>}
    </label>
  );
}

export function Pagination({
  meta,
  onPage,
}: {
  meta: PageMeta | undefined;
  onPage: (page: number) => void;
}) {
  if (!meta) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 pt-3 text-xs text-slate-400">
      <span>
        {meta.total === 0 ? "0 results" : `${(meta.page - 1) * meta.page_size + 1}–${Math.min(meta.page * meta.page_size, meta.total)} of ${meta.total}`}
      </span>
      <div className="flex items-center gap-2">
        <button className="btn-secondary px-2 py-1" disabled={!meta.has_prev} onClick={() => onPage(meta.page - 1)}>
          Previous
        </button>
        <span className="tabular-nums">
          Page {meta.page} / {Math.max(meta.pages, 1)}
        </span>
        <button className="btn-secondary px-2 py-1" disabled={!meta.has_next} onClick={() => onPage(meta.page + 1)}>
          Next
        </button>
      </div>
    </div>
  );
}

export function Modal({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-surface-950/80 p-4 backdrop-blur-sm">
      <div className="panel mt-12 w-full max-w-2xl">
        <header className="panel-header">
          <h2 className="text-sm font-semibold text-white">{title}</h2>
          <button className="btn-ghost p-1" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </header>
        <div className="p-4">{children}</div>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-white">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-slate-400">{description}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  const styles =
    tone === "warn"
      ? "border-amber-500/30 bg-amber-500/10 text-amber-200"
      : "border-nexus-600/40 bg-nexus-500/10 text-nexus-100";
  return <div className={`rounded-lg border px-3 py-2 text-xs ${styles}`}>{children}</div>;
}
