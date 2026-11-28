"""Networking and storage tests."""

from __future__ import annotations

from tests.conftest import create_node, register_tenant


async def _network(client, tenant) -> dict:
    response = await client.post(
        "/api/v1/networks",
        headers=tenant["headers"],
        json={"name": "private-net", "cidr": "10.20.0.0/16", "region": "eu-central"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_subnet_must_be_inside_network(client):
    tenant = await register_tenant(client)
    network = await _network(client, tenant)

    ok = await client.post(
        f"/api/v1/networks/{network['id']}/subnets",
        headers=tenant["headers"],
        json={"name": "apps", "cidr": "10.20.10.0/24"},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["gateway"] == "10.20.10.1"

    outside = await client.post(
        f"/api/v1/networks/{network['id']}/subnets",
        headers=tenant["headers"],
        json={"name": "bad", "cidr": "10.99.0.0/24"},
    )
    assert outside.status_code == 422


async def test_invalid_cidr_is_rejected(client):
    tenant = await register_tenant(client)
    response = await client.post(
        "/api/v1/networks",
        headers=tenant["headers"],
        json={"name": "bad-net", "cidr": "10.0.0.0/33"},
    )
    assert response.status_code == 422

    invalid = await client.post(
        "/api/v1/networks",
        headers=tenant["headers"],
        json={"name": "host-net", "cidr": "10.0.0.5/24"},
    )
    assert invalid.status_code == 422


async def test_ip_allocation_prevents_conflicts(client):
    tenant = await register_tenant(client)
    network = await _network(client, tenant)
    subnet = (
        await client.post(
            f"/api/v1/networks/{network['id']}/subnets",
            headers=tenant["headers"],
            json={"name": "apps", "cidr": "10.20.10.0/29"},
        )
    ).json()

    first = await client.post(
        "/api/v1/networks/ip-allocations",
        headers=tenant["headers"],
        json={"subnet_id": subnet["id"], "kind": "private"},
    )
    assert first.status_code == 201, first.text
    assert first.json()["ip_address"] == "10.20.10.2"  # .1 is the gateway

    explicit = await client.post(
        "/api/v1/networks/ip-allocations",
        headers=tenant["headers"],
        json={"subnet_id": subnet["id"], "kind": "private", "ip_address": "10.20.10.2"},
    )
    assert explicit.status_code == 409

    outside = await client.post(
        "/api/v1/networks/ip-allocations",
        headers=tenant["headers"],
        json={"subnet_id": subnet["id"], "kind": "private", "ip_address": "10.99.0.1"},
    )
    assert outside.status_code == 422


async def test_public_ip_consumes_quota(client):
    tenant = await register_tenant(client)
    network = await _network(client, tenant)
    subnet = (
        await client.post(
            f"/api/v1/networks/{network['id']}/subnets",
            headers=tenant["headers"],
            json={"name": "public", "cidr": "10.20.20.0/28"},
        )
    ).json()

    created = await client.post(
        "/api/v1/networks/ip-allocations",
        headers=tenant["headers"],
        json={"subnet_id": subnet["id"], "kind": "public"},
    )
    assert created.status_code == 201
    quota = (await client.get("/api/v1/quotas", headers=tenant["headers"])).json()
    assert quota["used_public_ips"] == 1

    released = await client.delete(
        f"/api/v1/networks/ip-allocations/{created.json()['id']}",
        headers=tenant["headers"],
    )
    assert released.status_code == 200
    quota = (await client.get("/api/v1/quotas", headers=tenant["headers"])).json()
    assert quota["used_public_ips"] == 0


async def test_security_group_rules_are_stored(client):
    tenant = await register_tenant(client)
    response = await client.post(
        "/api/v1/networks/security-groups",
        headers=tenant["headers"],
        json={
            "name": "web",
            "description": "HTTP ingress",
            "rules": [
                {
                    "direction": "ingress",
                    "protocol": "tcp",
                    "port_min": 443,
                    "port_max": 443,
                    "source_cidr": "0.0.0.0/0",
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["rules"][0]["port_min"] == 443


async def test_volume_lifecycle_and_snapshot(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    vm_id = (
        await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    ).json()["virtual_machines"][0]["id"]

    created = await client.post(
        "/api/v1/volumes", headers=tenant["headers"], json={"name": "data-disk", "size_gb": 100}
    )
    assert created.status_code == 201, created.text
    volume_id = created.json()["id"]

    quota = (await client.get("/api/v1/quotas", headers=tenant["headers"])).json()
    assert quota["used_storage_gb"] == vm_payload["disk_gb"] + 100

    attached = await client.post(
        f"/api/v1/volumes/{volume_id}/attach",
        headers=tenant["headers"],
        json={"virtual_machine_id": vm_id},
    )
    assert attached.status_code == 200
    assert attached.json()["status"] == "attached"

    blocked_delete = await client.delete(
        f"/api/v1/volumes/{volume_id}", headers=tenant["headers"]
    )
    assert blocked_delete.status_code == 409

    snapshot = await client.post(
        f"/api/v1/volumes/{volume_id}/snapshots",
        headers=tenant["headers"],
        json={"name": "before-upgrade"},
    )
    assert snapshot.status_code == 201
    assert snapshot.json()["status"] == "available"

    detached = await client.post(
        f"/api/v1/volumes/{volume_id}/detach", headers=tenant["headers"]
    )
    assert detached.status_code == 200

    deleted = await client.delete(f"/api/v1/volumes/{volume_id}", headers=tenant["headers"])
    assert deleted.status_code == 200
    quota = (await client.get("/api/v1/quotas", headers=tenant["headers"])).json()
    assert quota["used_storage_gb"] == vm_payload["disk_gb"]
