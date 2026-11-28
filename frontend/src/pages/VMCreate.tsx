import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Check, ChevronLeft, ChevronRight, Server } from "lucide-react";
import { api, query } from "../api";
import { useApi, formatBytes } from "../hooks";
import type { Page, VM } from "../types";
import { Badge, ErrorBox, Field, Notice, PageHeader, Panel } from "../components/ui";

const IMAGES = [
  { id: "ubuntu-24.04", label: "Ubuntu 24.04 LTS" },
  { id: "ubuntu-22.04", label: "Ubuntu 22.04 LTS" },
  { id: "debian-12", label: "Debian 12" },
  { id: "fedora-40", label: "Fedora 40" },
  { id: "rocky-9", label: "Rocky Linux 9" },
  { id: "alpine-3.20", label: "Alpine 3.20" },
  { id: "windows-server-2022", label: "Windows Server 2022" },
];

const REGIONS = ["eu-central", "us-east", "us-west", "ap-south"];
const ZONES = ["az-1", "az-2", "az-3"];

interface CreatedResponse {
  virtual_machines: VM[];
  jobs: number[];
  idempotent_replay: boolean;
}

export default function VMCreate() {
  const navigate = useNavigate();
  const quota = useApi<{ max_vcpu: number; used_vcpu: number; max_vms: number; used_vms: number }>("/quotas");
  const [step, setStep] = useState(1);
  const [form, setForm] = useState({
    name: `vm-${Math.random().toString(36).slice(2, 7)}`,
    image: "ubuntu-24.04",
    region: "eu-central",
    availability_zone: "az-1",
    vcpu: 2,
    memory_mb: 2048,
    disk_gb: 40,
    ssh_public_key: "",
    tags: "web",
    count: 1,
  });
  const [result, setResult] = useState<CreatedResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const update = (patch: Partial<typeof form>) => setForm((current) => ({ ...current, ...patch }));

  const submit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const payload = {
        name: form.name,
        image: form.image,
        region: form.region,
        availability_zone: form.availability_zone,
        vcpu: Number(form.vcpu),
        memory_mb: Number(form.memory_mb),
        disk_gb: Number(form.disk_gb),
        count: Number(form.count),
        ssh_public_key: form.ssh_public_key || undefined,
        tags: form.tags.split(",").map((tag) => tag.trim()).filter(Boolean),
      };
      const idempotencyKey = `ui-${crypto.randomUUID()}`;
      const response = await api<CreatedResponse>("/vms", {
        method: "POST",
        body: payload,
        headers: { "Idempotency-Key": idempotencyKey },
      });
      setResult(response);
      quota.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Provisioning request failed");
    } finally {
      setSubmitting(false);
    }
  };

  if (result) {
    return (
      <div>
        <PageHeader title="Provisioning started" description="Capacity is reserved and jobs are queued for the workers." />
        <Panel>
          <div className="space-y-4">
            <Notice>
              {result.virtual_machines.length} virtual machine(s) accepted · jobs{" "}
              {result.jobs.map((job) => `#${job}`).join(", ")}
              {result.idempotent_replay ? " · replayed idempotent request" : ""}
            </Notice>
            <div className="space-y-2">
              {result.virtual_machines.map((vm) => (
                <div key={vm.id} className="flex items-center justify-between rounded-lg border border-surface-700/60 px-3 py-2">
                  <div>
                    <p className="text-sm text-slate-200">{vm.name}</p>
                    <p className="mono text-[11px] text-slate-500">
                      {vm.vcpu} vCPU · {formatBytes(vm.memory_mb)} · {vm.disk_gb} GB · {vm.image}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <Badge value={vm.status} />
                    <Link className="link text-xs" to={`/vms/${vm.id}`}>Open</Link>
                  </div>
                </div>
              ))}
            </div>
            <div className="flex gap-2">
              <Link to="/vms" className="btn-primary">View inventory</Link>
              <Link to="/jobs" className="btn-secondary">Provisioning jobs</Link>
              <button className="btn-ghost" onClick={() => { setResult(null); setStep(1); }}>Provision another</button>
            </div>
          </div>
        </Panel>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Create virtual machine"
        description="Requests are validated, quota-checked and placed before a single transaction commits; provisioning then runs asynchronously."
      />

      <div className="mb-4 flex items-center gap-2 text-xs text-slate-500">
        {[1, 2, 3].map((value) => (
          <div key={value} className="flex items-center gap-2">
            <span
              className={`grid h-6 w-6 place-items-center rounded-full border text-[11px] ${
                step >= value ? "border-nexus-500 bg-nexus-500/15 text-nexus-200" : "border-surface-600 text-slate-500"
              }`}
            >
              {step > value ? <Check className="h-3 w-3" /> : value}
            </span>
            <span className={step === value ? "text-slate-200" : ""}>
              {value === 1 ? "Image & placement" : value === 2 ? "Resources" : "Access & review"}
            </span>
            {value < 3 && <span className="mx-1 h-px w-8 bg-surface-600" />}
          </div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Configuration" className="lg:col-span-2">
          {step === 1 && (
            <div className="space-y-4">
              <Field label="Name" hint="Lowercase letters, digits and hyphens.">
                <input className="input" value={form.name} onChange={(e) => update({ name: e.target.value })} />
              </Field>
              <Field label="Operating system image">
                <div className="grid gap-2 sm:grid-cols-2">
                  {IMAGES.map((image) => (
                    <button
                      key={image.id}
                      type="button"
                      onClick={() => update({ image: image.id })}
                      className={`rounded-lg border px-3 py-2 text-left text-sm transition ${
                        form.image === image.id
                          ? "border-nexus-500 bg-nexus-500/10 text-nexus-100"
                          : "border-surface-600 bg-surface-950/40 text-slate-300 hover:border-surface-500"
                      }`}
                    >
                      {image.label}
                      <span className="mono block text-[10px] text-slate-500">{image.id}</span>
                    </button>
                  ))}
                </div>
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Region">
                  <select className="input" value={form.region} onChange={(e) => update({ region: e.target.value })}>
                    {REGIONS.map((region) => <option key={region}>{region}</option>)}
                  </select>
                </Field>
                <Field label="Availability zone">
                  <select className="input" value={form.availability_zone} onChange={(e) => update({ availability_zone: e.target.value })}>
                    {ZONES.map((zone) => <option key={zone}>{zone}</option>)}
                  </select>
                </Field>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label="vCPU">
                  <input className="input" type="number" min={1} max={64} value={form.vcpu} onChange={(e) => update({ vcpu: Number(e.target.value) })} />
                </Field>
                <Field label="Memory (MB)" hint="Multiple of 256">
                  <input className="input" type="number" min={512} step={256} value={form.memory_mb} onChange={(e) => update({ memory_mb: Number(e.target.value) })} />
                </Field>
                <Field label="Disk (GB)">
                  <input className="input" type="number" min={10} max={2048} value={form.disk_gb} onChange={(e) => update({ disk_gb: Number(e.target.value) })} />
                </Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="SSH public key" hint="OpenSSH format (ssh-ed25519 / ssh-rsa).">
                  <textarea className="input h-24" value={form.ssh_public_key} onChange={(e) => update({ ssh_public_key: e.target.value })} placeholder="ssh-ed25519 AAAA… user@host" />
                </Field>
                <div className="space-y-3">
                  <Field label="Tags" hint="Comma separated; used for anti-affinity.">
                    <input className="input" value={form.tags} onChange={(e) => update({ tags: e.target.value })} />
                  </Field>
                  <Field label="Count" hint="1–10 machines in one atomic request.">
                    <input className="input" type="number" min={1} max={10} value={form.count} onChange={(e) => update({ count: Number(e.target.value) })} />
                  </Field>
                </div>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-3">
              <Notice>
                An <span className="mono">Idempotency-Key</span> is generated for this submission, so a retry returns the same
                virtual machines rather than double-reserving capacity.
              </Notice>
              <dl className="grid gap-3 sm:grid-cols-2">
                {[
                  ["Name", form.name],
                  ["Image", form.image],
                  ["Placement", `${form.region} / ${form.availability_zone}`],
                  ["Size", `${form.vcpu} vCPU · ${formatBytes(Number(form.memory_mb))} · ${form.disk_gb} GB`],
                  ["Count", String(form.count)],
                  ["Tags", form.tags || "none"],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-lg border border-surface-700/60 bg-surface-950/40 px-3 py-2">
                    <p className="label mb-0">{label}</p>
                    <p className="mono text-slate-200">{value}</p>
                  </div>
                ))}
              </dl>
              {error && <ErrorBox message={error} />}
            </div>
          )}

          <div className="mt-5 flex items-center justify-between">
            <button className="btn-secondary" disabled={step === 1} onClick={() => setStep(step - 1)}>
              <ChevronLeft className="h-4 w-4" /> Back
            </button>
            {step < 3 ? (
              <button className="btn-primary" onClick={() => setStep(step + 1)}>
                Continue <ChevronRight className="h-4 w-4" />
              </button>
            ) : (
              <button className="btn-primary" onClick={submit} disabled={submitting}>
                <Server className="h-4 w-4" /> {submitting ? "Submitting…" : "Provision virtual machine"}
              </button>
            )}
          </div>
        </Panel>

        <div className="space-y-4">
          <Panel title="Quota headroom" subtitle="Checked atomically before placement">
            {quota.data ? (
              <div className="space-y-2 text-xs text-slate-400">
                <p>vCPU: {quota.data.used_vcpu} / {quota.data.max_vcpu}</p>
                <p>VMs: {quota.data.used_vms} / {quota.data.max_vms}</p>
                <p className="pt-2 text-[11px] text-slate-500">
                  A request that would exceed any limit fails with <span className="mono">quota_exceeded</span> and reserves nothing.
                </p>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Loading quota…</p>
            )}
          </Panel>
          <Panel title="Placement" subtitle="Scheduler strategy: resource_aware">
            <p className="text-xs leading-relaxed text-slate-400">
              The scheduler filters nodes by region, availability zone, health and free capacity, then scores the
              survivors by weighted free CPU, memory, storage and current load. Capacity is reserved with a single
              conditional <span className="mono">UPDATE</span>, so concurrent requests cannot over-commit a node.
            </p>
            <Link to="/scheduler" className="link mt-3 inline-block text-xs">Compare strategies →</Link>
          </Panel>
        </div>
      </div>
    </div>
  );
}
