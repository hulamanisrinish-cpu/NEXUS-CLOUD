# Scheduler design

The scheduler answers one question: *given a request and the current capacity map, which node should host this machine?*
It must be fast, explainable, and safe when several requests arrive at once.

## 1. Inputs

- Request: `vcpu`, `memory_mb`, `disk_gb`, `region`, `availability_zone`, optional `anti_affinity_tags`.
- Inventory: every `compute_nodes` row with `total_*` and `reserved_*`.
- Configuration: `CPU_OVERSUBSCRIPTION_FACTOR`, `MEMORY_OVERSUBSCRIPTION_FACTOR`, scoring weights.

## 2. Hard constraints (filters)

A node is a candidate only if all hold:

| Constraint | Reason |
| --- | --- |
| `status == "online"` and `is_schedulable` | maintenance and drained nodes must not receive work |
| `region == request.region` | no cross-region placement |
| `availability_zone == request.availability_zone` (when given) | tenant topology control |
| `reserved_vcpu + vcpu <= total_vcpu * cpu_factor` | CPU capacity |
| `reserved_memory_mb + memory_mb <= total_memory_mb * mem_factor` | RAM capacity |
| `reserved_storage_gb + disk_gb <= total_storage_gb` | disk capacity |
| no anti-affinity tag match on the node | spread critical workloads |

## 3. Strategies

| Strategy | Selection rule | Trade-off |
| --- | --- | --- |
| `first_fit` | lowest node id that passes filters | cheapest to compute; packs into low ids and can leave fragmentation |
| `best_fit` | highest post-placement utilisation (least headroom) | reduces fragmentation; can create a hot node |
| `spread` | lowest pre-placement utilisation | balances load; spreads even when unnecessary |
| `resource_aware` | weighted score below | best default: balances free resources against current load |

### Scoring model

```
free_cpu   = (total_vcpu * cpu_factor   - reserved_vcpu   - vcpu)   / (total_vcpu * cpu_factor)
free_ram   = (total_memory_mb * mem_f  - reserved_memory - memory)  / (total_memory_mb * mem_f)
free_disk  = (total_storage_gb         - reserved_storage - disk)   / total_storage_gb

score = w_cpu·free_cpu + w_mem·free_ram + w_disk·free_disk − w_load·load
```

Defaults: `w_cpu=0.35`, `w_mem=0.35`, `w_disk=0.15`, `w_load=0.15` (`SCHEDULER_WEIGHT_*`). `load` is the node's current
utilisation, so a busy node is penalised even when it still has room. Score is clamped to `[0, 1]`.

The chosen strategy is `SCHEDULER_STRATEGY` (default `resource_aware`); `/scheduler/preview` evaluates all four for
comparison and marks the recommendation.

## 4. Placement is not a reservation

The scheduler *proposes*. The API then reserves capacity with a conditional update:

```sql
UPDATE compute_nodes
   SET reserved_vcpu = reserved_vcpu + :vcpu,
       reserved_memory_mb = reserved_memory_mb + :mem,
       reserved_storage_gb = reserved_storage_gb + :disk
 WHERE id = :node
   AND reserved_vcpu + :vcpu <= total_vcpu * :cpu_factor
   AND reserved_memory_mb + :mem <= total_memory_mb * :mem_factor
   AND reserved_storage_gb + :disk <= total_storage_gb;
```

If another request consumed the capacity between scoring and reservation, `rowcount == 0` and the caller re-schedules
against the next best node. This closes the read-then-write race that naive schedulers have.

```mermaid
sequenceDiagram
    participant R1 as Request A
    participant R2 as Request B
    participant S as Scheduler
    participant D as Database
    R1->>S: place(4 vCPU)
    R2->>S: place(4 vCPU)
    S-->>R1: node-1 (6 vCPU free)
    S-->>R2: node-1 (6 vCPU free)
    R1->>D: reserve on node-1 → rowcount 1
    R2->>D: reserve on node-1 → rowcount 0
    R2->>S: re-place → node-2
```

## 5. Oversubscription

Off by default (`1.0`). Setting `CPU_OVERSUBSCRIPTION_FACTOR=2.0` means the scheduler will *count* twice the physical
cores as available. This is a real trade-off, not a free win: it is only appropriate when workloads are known to be
bursty, and it is why the factor is explicit configuration rather than a hidden constant.

## 6. Reservations

`resource_reservations` holds time-bounded holds with `expires_at` (`RESERVATION_TTL_MINUTES`, default 15). Reservations
are confirmed when provisioning succeeds and released when it fails or expires. The reconciler also releases stale
reservations whose VM no longer exists, which recovers from any code path that forgot to release.

## 7. Determinism and explainability

`/scheduler/preview` returns, per strategy: evaluated node count, feasible node count, selected node, score, order-book
of candidates with scores and rejection reasons, and elapsed milliseconds. Operators can answer "why did this land on
node-3?" without reading logs.

## 8. Complexity

Per request: `O(n)` over nodes for filtering plus `O(k log k)` if sorting candidates, where `n` is the node count and
`k` the feasible subset. For the node counts this control plane targets (tens to low hundreds), an in-process pass is
appropriate; the design leaves room for a capacity index later.

## 9. Tests

`tests/test_scheduler.py` covers: each strategy's distinguishing behaviour, region/AZ filtering, maintenance
exclusion, anti-affinity, oversubscription on/off, empty-candidate handling, determinism of tie-breaking, and that
preview performs no writes. `tests/test_quota.py` covers the concurrent-reservation race at the database level.
