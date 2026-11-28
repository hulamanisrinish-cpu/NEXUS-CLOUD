"""Resource-aware VM placement.

Strategies
----------
``first_fit``
    First feasible node ordered by id. Cheapest; tends to fill node 1 first.
``best_fit``
    Minimises the leftover headroom after placement (tightest fit), which
    reduces fragmentation across nodes.
``spread``
    Chooses the feasible node with the lowest current utilisation, distributing
    load evenly.
``resource_aware``
    Weighted score over free CPU/RAM/disk *after* placement plus a current-load
    penalty. Weights are configurable through ``SCHEDULER_WEIGHT_*``.

Feasibility always enforces node health, schedulability, region/AZ placement
constraints and capacity (optionally oversubscribed by an explicit factor).
The selected capacity is then reserved with a single conditional ``UPDATE`` so
two concurrent schedulers cannot both claim the last slot.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import rowcount
from app.core.errors import CapacityExhausted, ValidationFailure
from app.core.metrics import SCHEDULER_DECISIONS, SCHEDULER_DURATION, SCHEDULER_SCORE
from app.models import ComputeNode, VirtualMachine
from app.models.enums import NodeStatus

STRATEGIES = ("first_fit", "best_fit", "spread", "resource_aware")


@dataclass(slots=True)
class PlacementRequest:
    vcpu: int
    memory_mb: int
    disk_gb: int
    region: str
    availability_zone: str | None = None
    strategy: str | None = None
    anti_affinity_tags: list[str] = field(default_factory=list)
    prefer_node_id: int | None = None


@dataclass(slots=True)
class Candidate:
    node: ComputeNode
    feasible: bool
    reason: str | None
    score: float = 0.0


@dataclass(slots=True)
class PlacementDecision:
    strategy: str
    selected: ComputeNode | None
    score: float | None
    evaluated: int
    feasible: int
    latency_ms: float
    candidates: list[Candidate]

    @property
    def node_id(self) -> int | None:
        return self.selected.id if self.selected else None


def _capacity_limits(node: ComputeNode) -> tuple[float, float, float]:
    return (
        node.total_vcpu * settings.CPU_OVERSUBSCRIPTION_FACTOR,
        node.total_memory_mb * settings.MEMORY_OVERSUBSCRIPTION_FACTOR,
        float(node.total_storage_gb),
    )


def _fits(node: ComputeNode, request: PlacementRequest) -> bool:
    cpu_limit, mem_limit, disk_limit = _capacity_limits(node)
    return (
        node.reserved_vcpu + request.vcpu <= cpu_limit
        and node.reserved_memory_mb + request.memory_mb <= mem_limit
        and node.reserved_storage_gb + request.disk_gb <= disk_limit
    )


def _free_ratios(node: ComputeNode, request: PlacementRequest) -> tuple[float, float, float]:
    cpu_limit, mem_limit, disk_limit = _capacity_limits(node)
    cpu = max(0.0, (cpu_limit - node.reserved_vcpu - request.vcpu)) / cpu_limit
    mem = max(0.0, (mem_limit - node.reserved_memory_mb - request.memory_mb)) / mem_limit
    disk = max(0.0, (disk_limit - node.reserved_storage_gb - request.disk_gb)) / disk_limit
    return cpu, mem, disk


def _resource_aware_score(node: ComputeNode, request: PlacementRequest) -> float:
    cpu, mem, disk = _free_ratios(node, request)
    load_penalty = node.utilization
    score = (
        settings.SCHEDULER_WEIGHT_CPU * cpu
        + settings.SCHEDULER_WEIGHT_MEMORY * mem
        + settings.SCHEDULER_WEIGHT_STORAGE * disk
        - settings.SCHEDULER_WEIGHT_LOAD * load_penalty
    )
    return round(score, 6)


def _best_fit_score(node: ComputeNode, request: PlacementRequest) -> float:
    cpu, mem, disk = _free_ratios(node, request)
    # Tightest fit = lowest remaining headroom (negated so higher is better).
    return round(1.0 - (cpu + mem + disk) / 3, 6)


def _spread_score(node: ComputeNode, request: PlacementRequest) -> float:
    cpu_limit, mem_limit, disk_limit = _capacity_limits(node)
    after = (
        (node.reserved_vcpu + request.vcpu) / cpu_limit
        + (node.reserved_memory_mb + request.memory_mb) / mem_limit
        + (node.reserved_storage_gb + request.disk_gb) / disk_limit
    ) / 3
    return round(1.0 - after, 6)


async def _anti_affinity_node_ids(
    session: AsyncSession, tags: list[str], exclude_vm_id: int | None = None
) -> set[int]:
    if not tags:
        return set()
    stmt = select(VirtualMachine.node_id, VirtualMachine.tags).where(
        VirtualMachine.deleted_at.is_(None), VirtualMachine.node_id.is_not(None)
    )
    if exclude_vm_id:
        stmt = stmt.where(VirtualMachine.id != exclude_vm_id)
    blocked: set[int] = set()
    for node_id, vm_tags in (await session.execute(stmt)).all():
        if node_id is not None and set(vm_tags or []) & set(tags):
            blocked.add(int(node_id))
    return blocked


async def evaluate(
    session: AsyncSession,
    request: PlacementRequest,
    *,
    exclude_vm_id: int | None = None,
) -> PlacementDecision:
    strategy = (request.strategy or settings.SCHEDULER_STRATEGY).lower()
    if strategy not in STRATEGIES:
        raise ValidationFailure(
            f"Unknown scheduling strategy '{strategy}'",
            details={"supported": list(STRATEGIES)},
        )
    started = time.perf_counter()

    stmt = select(ComputeNode).where(
        ComputeNode.status == NodeStatus.ONLINE,
        ComputeNode.is_schedulable.is_(True),
        ComputeNode.region == request.region,
    )
    if request.availability_zone:
        stmt = stmt.where(ComputeNode.availability_zone == request.availability_zone)
    nodes = list((await session.execute(stmt.order_by(ComputeNode.id))).scalars().all())
    blocked = await _anti_affinity_node_ids(session, request.anti_affinity_tags, exclude_vm_id)

    candidates: list[Candidate] = []
    for node in nodes:
        reason = None
        if node.id in blocked:
            reason = "anti-affinity conflict with an existing workload"
        elif not _fits(node, request):
            reason = "insufficient free capacity"
        candidates.append(Candidate(node=node, feasible=reason is None, reason=reason))

    feasible = [candidate for candidate in candidates if candidate.feasible]
    for candidate in feasible:
        if strategy == "first_fit":
            candidate.score = 1.0
        elif strategy == "best_fit":
            candidate.score = _best_fit_score(candidate.node, request)
        elif strategy == "spread":
            candidate.score = _spread_score(candidate.node, request)
        else:
            candidate.score = _resource_aware_score(candidate.node, request)

    selected: Candidate | None = None
    if feasible:
        if strategy == "first_fit":
            preferred = [c for c in feasible if c.node.id == request.prefer_node_id]
            selected = preferred[0] if preferred else feasible[0]
        else:
            if request.prefer_node_id:
                preferred = [c for c in feasible if c.node.id == request.prefer_node_id]
                if preferred:
                    selected = preferred[0]
            if selected is None:
                selected = max(feasible, key=lambda c: (c.score, -c.node.id))

    latency_ms = round((time.perf_counter() - started) * 1000, 3)
    SCHEDULER_DURATION.labels(strategy=strategy).observe(latency_ms / 1000)
    SCHEDULER_DECISIONS.labels(
        strategy=strategy, outcome="placed" if selected else "no_capacity"
    ).inc()
    if selected:
        SCHEDULER_SCORE.labels(strategy=strategy).observe(max(0.0, min(1.0, selected.score)))

    return PlacementDecision(
        strategy=strategy,
        selected=selected.node if selected else None,
        score=selected.score if selected else None,
        evaluated=len(candidates),
        feasible=len(feasible),
        latency_ms=latency_ms,
        candidates=candidates,
    )


async def compare_strategies(
    session: AsyncSession, request: PlacementRequest
) -> list[PlacementDecision]:
    decisions = []
    for strategy in STRATEGIES:
        decisions.append(
            await evaluate(
                session,
                PlacementRequest(
                    vcpu=request.vcpu,
                    memory_mb=request.memory_mb,
                    disk_gb=request.disk_gb,
                    region=request.region,
                    availability_zone=request.availability_zone,
                    strategy=strategy,
                    anti_affinity_tags=request.anti_affinity_tags,
                ),
            )
        )
    return decisions


async def reserve_capacity(
    session: AsyncSession, node: ComputeNode, request: PlacementRequest
) -> bool:
    """Atomically reserve capacity on a node.

    The comparison happens inside the ``UPDATE``, so concurrent reservations
    cannot over-commit a node even without explicit row locks. This works on
    both PostgreSQL and SQLite.
    """
    cpu_limit, mem_limit, disk_limit = _capacity_limits(node)
    stmt = (
        update(ComputeNode)
        .where(
            ComputeNode.id == node.id,
            ComputeNode.status == NodeStatus.ONLINE,
            ComputeNode.is_schedulable.is_(True),
            ComputeNode.reserved_vcpu + request.vcpu <= cpu_limit,
            ComputeNode.reserved_memory_mb + request.memory_mb <= mem_limit,
            ComputeNode.reserved_storage_gb + request.disk_gb <= disk_limit,
        )
        .values(
            reserved_vcpu=ComputeNode.reserved_vcpu + request.vcpu,
            reserved_memory_mb=ComputeNode.reserved_memory_mb + request.memory_mb,
            reserved_storage_gb=ComputeNode.reserved_storage_gb + request.disk_gb,
        )
    )
    result = await session.execute(stmt)
    return rowcount(result) == 1


async def release_capacity(
    session: AsyncSession, node_id: int, request: PlacementRequest
) -> None:
    from sqlalchemy import case

    await session.execute(
        update(ComputeNode)
        .where(ComputeNode.id == node_id)
        .values(
            reserved_vcpu=case(
                (ComputeNode.reserved_vcpu - request.vcpu < 0, 0),
                else_=ComputeNode.reserved_vcpu - request.vcpu,
            ),
            reserved_memory_mb=case(
                (ComputeNode.reserved_memory_mb - request.memory_mb < 0, 0),
                else_=ComputeNode.reserved_memory_mb - request.memory_mb,
            ),
            reserved_storage_gb=case(
                (ComputeNode.reserved_storage_gb - request.disk_gb < 0, 0),
                else_=ComputeNode.reserved_storage_gb - request.disk_gb,
            ),
        )
    )


async def place_and_reserve(
    session: AsyncSession, request: PlacementRequest
) -> tuple[ComputeNode, PlacementDecision]:
    """Evaluate and reserve, retrying other candidates if a race is lost."""
    decision = await evaluate(session, request)
    if decision.selected is None:
        raise CapacityExhausted(
            "No compute node has enough capacity for this request",
            details={
                "strategy": decision.strategy,
                "evaluated_nodes": decision.evaluated,
                "feasible_nodes": decision.feasible,
                "region": request.region,
                "availability_zone": request.availability_zone,
                "vcpu": request.vcpu,
                "memory_mb": request.memory_mb,
                "disk_gb": request.disk_gb,
            },
        )

    selected_id = decision.selected.id
    ordered = sorted(
        [c for c in decision.candidates if c.feasible],
        key=lambda c: c.node.id == selected_id,
        reverse=True,
    )
    for candidate in ordered:
        if await reserve_capacity(session, candidate.node, request):
            return candidate.node, decision
    raise CapacityExhausted(
        "Capacity was taken by a concurrent request; retry the operation",
        details={"strategy": decision.strategy},
    )
