"""Networking services: CIDR containment and conflict-free IP allocation."""

from __future__ import annotations

import ipaddress

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, ValidationFailure
from app.models import IPAllocation, Network, Subnet, VirtualMachine
from app.models.enums import IPKind
from app.schemas.networking import IPAllocationCreate, NetworkCreate, SubnetCreate
from app.services import audit
from app.services import quota as quota_service
from app.services.quota import QuotaRequest


async def create_network(
    session: AsyncSession,
    *,
    organization_id: int,
    payload: NetworkCreate,
    actor_user_id: int | None,
) -> Network:
    existing = (
        await session.execute(
            select(Network).where(
                Network.organization_id == organization_id, Network.name == payload.name
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise Conflict("A network with that name already exists")
    network = Network(
        organization_id=organization_id,
        name=payload.name,
        cidr=payload.cidr,
        region=payload.region,
        description=payload.description,
    )
    session.add(network)
    audit.record(
        session,
        action="network.created",
        resource_type="network",
        resource_id=payload.name,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        details={"cidr": payload.cidr},
    )
    await session.commit()
    await session.refresh(network)
    return network


async def create_subnet(
    session: AsyncSession,
    *,
    organization_id: int,
    network: Network,
    payload: SubnetCreate,
) -> Subnet:
    if network.organization_id != organization_id:
        raise NotFound("Network not found")
    network_block: ipaddress.IPv4Network = ipaddress.ip_network(network.cidr)  # type: ignore[assignment]
    subnet_block: ipaddress.IPv4Network = ipaddress.ip_network(payload.cidr)  # type: ignore[assignment]
    if not subnet_block.subnet_of(network_block):
        raise ValidationFailure(
            f"Subnet {subnet_block} is not contained in network {network_block}"
        )
    gateways = [str(next(subnet_block.hosts()))] if subnet_block.num_addresses > 2 else []
    gateway = payload.gateway or (gateways[0] if gateways else None)
    if gateway and ipaddress.ip_address(gateway) not in subnet_block:
        raise ValidationFailure("Gateway must belong to the subnet CIDR")
    subnet = Subnet(
        network_id=network.id,
        organization_id=organization_id,
        name=payload.name,
        cidr=str(subnet_block),
        gateway=gateway,
    )
    session.add(subnet)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Conflict("That subnet already exists in this network") from exc
    await session.refresh(subnet)
    return subnet


def _usable_hosts(subnet: Subnet) -> list[str]:
    block = ipaddress.ip_network(subnet.cidr)
    if block.num_addresses <= 2:
        return []
    return [str(host) for host in block.hosts()]


async def allocate_ip(
    session: AsyncSession,
    *,
    organization_id: int,
    payload: IPAllocationCreate,
    actor_user_id: int | None,
) -> IPAllocation:
    subnet = (
        await session.execute(
            select(Subnet).where(
                Subnet.id == payload.subnet_id, Subnet.organization_id == organization_id
            )
        )
    ).scalar_one_or_none()
    if subnet is None:
        raise NotFound("Subnet not found")

    if payload.virtual_machine_id is not None:
        vm = (
            await session.execute(
                select(VirtualMachine).where(
                    VirtualMachine.id == payload.virtual_machine_id,
                    VirtualMachine.organization_id == organization_id,
                    VirtualMachine.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if vm is None:
            raise NotFound("Virtual machine not found")

    taken = set(
        (
            await session.execute(
                select(IPAllocation.ip_address).where(IPAllocation.subnet_id == subnet.id)
            )
        )
        .scalars()
        .all()
    )
    if subnet.gateway:
        taken.add(subnet.gateway)
    candidate: str
    if payload.ip_address:
        candidate = str(ipaddress.ip_address(payload.ip_address))
        if candidate not in set(_usable_hosts(subnet)):
            raise ValidationFailure("Requested IP is not a usable address in this subnet")
        if candidate in taken:
            raise Conflict("That IP address is already allocated", details={"ip": candidate})
    else:
        free = next((ip for ip in _usable_hosts(subnet) if ip not in taken), None)
        if free is None:
            raise Conflict("Subnet has no free IP addresses")
        candidate = free

    if payload.kind == IPKind.PUBLIC:
        await quota_service.reserve(session, organization_id, QuotaRequest(public_ips=1))

    allocation = IPAllocation(
        organization_id=organization_id,
        subnet_id=subnet.id,
        virtual_machine_id=payload.virtual_machine_id,
        ip_address=candidate,
        kind=payload.kind,
    )
    session.add(allocation)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Conflict(
            "That IP address was allocated concurrently", details={"ip": candidate}
        ) from exc
    audit.record(
        session,
        action="ip.allocated",
        resource_type="ip_allocation",
        resource_id=candidate,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        details={"subnet_id": subnet.id, "kind": payload.kind.value},
    )
    await session.commit()
    await session.refresh(allocation)
    return allocation


async def release_ip(
    session: AsyncSession, *, organization_id: int, allocation_id: int, actor_user_id: int | None
) -> None:
    allocation = (
        await session.execute(
            select(IPAllocation).where(
                IPAllocation.id == allocation_id,
                IPAllocation.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if allocation is None:
        raise NotFound("IP allocation not found")
    if allocation.kind == IPKind.PUBLIC:
        await quota_service.release(session, organization_id, QuotaRequest(public_ips=1))
    await session.delete(allocation)
    audit.record(
        session,
        action="ip.released",
        resource_type="ip_allocation",
        resource_id=allocation.ip_address,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
    )
    await session.commit()
