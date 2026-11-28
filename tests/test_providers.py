"""Infrastructure provider adapter tests (mock + Proxmox with a mocked transport)."""

from __future__ import annotations

import httpx
import pytest

from app.providers import InstanceSpec, ProviderAuthError, ProviderNotFound
from app.providers.proxmox import ProxmoxProvider
from tests.conftest import create_node  # noqa: F401  (ensures fixtures import cleanly)


def _spec() -> InstanceSpec:
    return InstanceSpec(
        name="web-01",
        vcpu=2,
        memory_mb=2048,
        disk_gb=40,
        image="ubuntu-24.04",
        node_ref="pve",
        region="eu-central",
        availability_zone="az-1",
    )


def _proxmox(handler) -> ProxmoxProvider:  # noqa: ANN001
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(
        transport=transport, base_url="https://pve.example:8006/api2/json", timeout=5
    )
    return ProxmoxProvider(
        base_url="https://pve.example:8006",
        token_id="nexus@pve!api",
        token_secret="secret",
        client=client,
        default_node="pve",
    )


async def test_proxmox_create_and_status_mapping():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.replace("/api2/json", "")
        calls.append(f"{request.method} {path}")
        if path == "/cluster/nextid":
            return httpx.Response(200, json={"data": 101})
        if path == "/nodes/pve/qemu" and request.method == "POST":
            body = request.content.decode()
            assert "vmid=101" in body
            return httpx.Response(200, json={"data": "UPID:pve:0001"})
        if path == "/nodes/pve/tasks/UPID:pve:0001/status":
            return httpx.Response(200, json={"data": {"status": "stopped", "exitstatus": "OK"}})
        if path == "/nodes/pve/qemu/101/status/current":
            return httpx.Response(200, json={"data": {"status": "running"}})
        if path == "/nodes/pve/qemu/101/config":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "name": "web-01",
                        "cores": 2,
                        "memory": 2048,
                        "scsi0": "local-lvm:40",
                    }
                },
            )
        if path == "/nodes/pve/qemu/101/agent/network-get-interfaces":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "result": [
                            {
                                "name": "eth0",
                                "ip-addresses": [
                                    {"ip-address-type": "ipv4", "ip-address": "10.0.0.15"}
                                ],
                            }
                        ]
                    }
                },
            )
        if path == "/version":
            return httpx.Response(200, json={"data": {"version": "8.2.4"}})
        return httpx.Response(404, json={"data": None})

    provider = _proxmox(handler)
    info = await provider.create_instance(_spec(), request_key="vm:1:create")
    assert info.instance_id == "101"
    assert info.state == "running"
    assert info.vcpu == 2
    assert info.memory_mb == 2048
    assert info.disk_gb == 40
    assert info.ip_address == "10.0.0.15"
    assert await provider.health() is True
    await provider.close()
    assert "POST /nodes/pve/qemu" in calls


async def test_proxmox_auth_error_is_not_retryable():
    provider = _proxmox(lambda request: httpx.Response(401, json={"data": None}))
    with pytest.raises(ProviderAuthError) as exc:
        await provider.list_instances()
    assert exc.value.retryable is False
    await provider.close()


async def test_proxmox_missing_instance_maps_to_not_found():
    provider = _proxmox(lambda request: httpx.Response(404, json={"data": None}))
    assert await provider.get_instance("999") is None
    await provider.close()


async def test_proxmox_list_instances():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/cluster/resources"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "type": "qemu",
                            "vmid": 200,
                            "name": "api-01",
                            "status": "running",
                            "node": "pve",
                            "maxcpu": 4,
                            "maxmem": 8 * 1024 * 1024 * 1024,
                            "maxdisk": 80 * 1024 * 1024 * 1024,
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"data": None})

    provider = _proxmox(handler)
    instances = await provider.list_instances()
    assert len(instances) == 1
    assert instances[0].instance_id == "200"
    assert instances[0].memory_mb == 8192
    await provider.close()


async def test_proxmox_provider_requires_credentials():
    with pytest.raises(ProviderAuthError):
        ProxmoxProvider(base_url="", token_id="", token_secret="")


async def test_provider_unknown_operations_fail_cleanly():
    provider = _proxmox(lambda request: httpx.Response(404, json={"data": None}))
    with pytest.raises(ProviderNotFound):
        await provider.start_instance("4242")
    await provider.close()
