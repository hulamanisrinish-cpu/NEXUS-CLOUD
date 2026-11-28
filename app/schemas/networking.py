"""Networking schemas with CIDR validation."""

from __future__ import annotations

import ipaddress
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import IPKind
from app.schemas.common import ORMModel


def validate_cidr(value: str) -> str:
    try:
        network = ipaddress.ip_network(value, strict=True)
    except ValueError as exc:
        raise ValueError(f"Invalid CIDR block: {value}") from exc
    if network.version != 4:
        raise ValueError("Only IPv4 CIDR blocks are supported")
    if network.prefixlen > 29:
        raise ValueError("CIDR block must allow at least 4 usable addresses (prefix <= /29)")
    return str(network)


class NetworkCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    cidr: str
    region: str = "eu-central"
    description: str = Field(default="", max_length=255)

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, value: str) -> str:
        return validate_cidr(value)


class NetworkRead(ORMModel):
    id: int
    organization_id: int
    name: str
    cidr: str
    region: str
    description: str
    created_at: datetime


class SubnetCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    cidr: str
    gateway: str | None = None

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, value: str) -> str:
        return validate_cidr(value)


class SubnetRead(ORMModel):
    id: int
    network_id: int
    name: str
    cidr: str
    gateway: str | None = None
    created_at: datetime


class IPAllocationCreate(BaseModel):
    subnet_id: int
    kind: IPKind = IPKind.PRIVATE
    virtual_machine_id: int | None = None
    ip_address: str | None = None

    @field_validator("ip_address")
    @classmethod
    def _ip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(ipaddress.ip_address(value))
        except ValueError as exc:
            raise ValueError("Invalid IP address") from exc


class IPAllocationRead(ORMModel):
    id: int
    subnet_id: int
    virtual_machine_id: int | None
    ip_address: str
    kind: IPKind
    created_at: datetime


class FirewallRule(BaseModel):
    direction: str = Field(pattern="^(ingress|egress)$")
    protocol: str = Field(pattern="^(tcp|udp|icmp)$")
    port_min: int | None = Field(default=None, ge=1, le=65535)
    port_max: int | None = Field(default=None, ge=1, le=65535)
    source_cidr: str = "0.0.0.0/0"
    description: str = Field(default="", max_length=120)

    @field_validator("source_cidr")
    @classmethod
    def _source(cls, value: str) -> str:
        try:
            return str(ipaddress.ip_network(value, strict=False))
        except ValueError as exc:
            raise ValueError("Invalid source CIDR") from exc


class SecurityGroupCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=255)
    rules: list[FirewallRule] = []


class SecurityGroupRead(ORMModel):
    id: int
    organization_id: int
    name: str
    description: str
    rules: list[dict]
    created_at: datetime
