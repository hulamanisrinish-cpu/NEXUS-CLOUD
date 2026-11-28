export type VMStatus =
  | "requested"
  | "queued"
  | "provisioning"
  | "running"
  | "stopping"
  | "stopped"
  | "restarting"
  | "failed"
  | "deleting"
  | "deleted";

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type JobType = "create" | "start" | "stop" | "restart" | "delete" | "snapshot";

export interface PageMeta {
  page: number;
  page_size: number;
  total: number;
  pages: number;
  has_next: boolean;
  has_prev: boolean;
}

export interface Page<T> {
  items: T[];
  meta: PageMeta;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
  is_superuser: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface MembershipSummary {
  organization_id: number;
  organization_name: string;
  organization_slug: string;
  role: string;
  permissions: string[];
}

export interface Me extends User {
  memberships: MembershipSummary[];
  organization_id: number | null;
  role: string | null;
  permissions: string[];
}

export interface Organization {
  id: number;
  name: string;
  slug: string;
  is_active: boolean;
  created_at: string;
}

export interface VM {
  id: number;
  organization_id: number;
  name: string;
  hostname: string;
  status: VMStatus;
  vcpu: number;
  memory_mb: number;
  disk_gb: number;
  image: string;
  region: string;
  availability_zone: string;
  tags: string[];
  metadata_json: Record<string, unknown>;
  node_id: number | null;
  provider: string;
  provider_instance_id: string | null;
  public_ip: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface Transition {
  id: number;
  from_status: VMStatus | null;
  to_status: VMStatus;
  reason: string | null;
  error_detail: string | null;
  actor_user_id: number | null;
  created_at: string;
}

export interface Job {
  id: number;
  organization_id: number;
  virtual_machine_id: number | null;
  job_type: JobType;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  available_at: string;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  attempts_history?: JobAttempt[];
}

export interface JobAttempt {
  attempt_no: number;
  status: JobStatus;
  worker_id: string | null;
  error: string | null;
  duration_ms: number | null;
  started_at: string;
  finished_at: string | null;
}

export interface Node {
  id: number;
  name: string;
  region: string;
  availability_zone: string;
  provider: string;
  status: "online" | "maintenance" | "offline";
  is_schedulable: boolean;
  total_vcpu: number;
  total_memory_mb: number;
  total_storage_gb: number;
  reserved_vcpu: number;
  reserved_memory_mb: number;
  reserved_storage_gb: number;
  free_vcpu: number;
  free_memory_mb: number;
  free_storage_gb: number;
  utilization: number;
  last_heartbeat_at: string | null;
  created_at: string;
}

export interface Quota {
  max_vms: number;
  max_vcpu: number;
  max_memory_mb: number;
  max_storage_gb: number;
  max_public_ips: number;
  max_active_jobs: number;
  used_vms: number;
  used_vcpu: number;
  used_memory_mb: number;
  used_storage_gb: number;
  used_public_ips: number;
  used_active_jobs: number;
  updated_at: string;
}

export interface QuotaUsage {
  resource: string;
  used: number;
  limit: number;
  utilization: number;
}

export interface Network {
  id: number;
  organization_id: number;
  name: string;
  cidr: string;
  region: string;
  description: string;
  created_at: string;
}

export interface Subnet {
  id: number;
  network_id: number;
  name: string;
  cidr: string;
  gateway: string | null;
  created_at: string;
}

export interface IPAllocation {
  id: number;
  subnet_id: number;
  virtual_machine_id: number | null;
  ip_address: string;
  kind: "private" | "public";
  created_at: string;
}

export interface SecurityGroup {
  id: number;
  organization_id: number;
  name: string;
  description: string;
  rules: Array<Record<string, unknown>>;
  created_at: string;
}

export interface Volume {
  id: number;
  organization_id: number;
  name: string;
  size_gb: number;
  status: string;
  node_id: number | null;
  provider: string;
  attached_vm_id: number | null;
  created_at: string;
}

export interface Snapshot {
  id: number;
  volume_id: number;
  name: string;
  size_gb: number;
  status: string;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  organization_id: number | null;
  actor_user_id: number | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: "success" | "failure" | "denied";
  ip_address: string | null;
  request_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ReconcileRun {
  id: number;
  organization_id: number | null;
  status: "running" | "completed" | "failed";
  resources_checked: number;
  discrepancy_count: number;
  autohealed_count: number;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  issues?: ReconcileIssue[];
}

export interface ReconcileIssue {
  id: number;
  kind: string;
  severity: "info" | "warning" | "critical";
  organization_id: number | null;
  virtual_machine_id: number | null;
  provider_ref: string | null;
  details: Record<string, unknown>;
  resolved: boolean;
  created_at: string;
}

export interface Member {
  id: number;
  user_id: number;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
}

export interface Role {
  id: number;
  key: string;
  name: string;
  description: string;
  permissions: string[];
}

export interface APIKey {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
  key?: string;
}

export interface DashboardSummary {
  organization_id: number;
  vms: Record<string, number>;
  jobs: Record<string, number>;
  capacity: {
    nodes: number;
    online: number;
    total_vcpu: number;
    reserved_vcpu: number;
    total_memory_mb: number;
    reserved_memory_mb: number;
    total_storage_gb: number;
    reserved_storage_gb: number;
  };
  reservations: Record<string, number>;
  quota: QuotaUsage[];
  reconciliation_open_issues: number;
  recent_audit: Array<{
    id: number;
    action: string;
    resource_type: string;
    resource_id: string | null;
    outcome: string;
    created_at: string;
  }>;
}

export interface SchedulerDecision {
  strategy: string;
  selected_node_id: number | null;
  selected_node_name: string | null;
  score: number | null;
  evaluated_nodes: number;
  feasible_nodes: number;
  latency_ms: number;
  candidates: Array<{
    node_id: number;
    node_name: string;
    score: number;
    feasible: boolean;
    reason: string | null;
  }>;
}

export interface SchedulerComparison {
  decisions: SchedulerDecision[];
  recommendation: string;
}
