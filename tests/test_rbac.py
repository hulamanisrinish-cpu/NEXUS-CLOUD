"""Role-based access control tests."""

from __future__ import annotations

from tests.conftest import add_member, create_node, register_tenant


async def test_viewer_is_read_only(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    viewer = await add_member(
        client, tenant, email=f"viewer-{tenant['slug']}@example.com", role="viewer"
    )

    assert (await client.get("/api/v1/vms", headers=viewer["headers"])).status_code == 200

    denied = await client.post("/api/v1/vms", headers=viewer["headers"], json=vm_payload)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"

    members = await client.get(
        f"/api/v1/organizations/{tenant['organization_id']}/members",
        headers=viewer["headers"],
    )
    assert members.status_code == 200

    invite = await client.post(
        f"/api/v1/organizations/{tenant['organization_id']}/members",
        headers=viewer["headers"],
        json={"email": "someone@example.com", "role": "viewer"},
    )
    assert invite.status_code == 403


async def test_operator_can_manage_vms_but_not_organization(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    operator = await add_member(
        client, tenant, email=f"ops-{tenant['slug']}@example.com", role="infra_operator"
    )

    created = await client.post("/api/v1/vms", headers=operator["headers"], json=vm_payload)
    assert created.status_code == 201, created.text

    quota_change = await client.put(
        "/api/v1/quotas", headers=operator["headers"], json={"max_vms": 500}
    )
    assert quota_change.status_code == 403

    org_update = await client.patch(
        f"/api/v1/organizations/{tenant['organization_id']}",
        headers=operator["headers"],
        json={"name": "Renamed"},
    )
    assert org_update.status_code == 403


async def test_node_registration_requires_platform_admin(client):
    tenant = await register_tenant(client)
    payload = {
        "name": "new-node",
        "total_vcpu": 16,
        "total_memory_mb": 65536,
        "total_storage_gb": 1000,
    }
    response = await client.post("/api/v1/compute-nodes", headers=tenant["headers"], json=payload)
    assert response.status_code == 403


async def test_owner_cannot_grant_super_admin(client):
    tenant = await register_tenant(client)
    response = await client.post(
        f"/api/v1/organizations/{tenant['organization_id']}/members",
        headers=tenant["headers"],
        json={"email": "anyone@example.com", "role": "super_admin"},
    )
    assert response.status_code == 422


async def test_member_can_be_removed_and_access_revoked(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    viewer = await add_member(
        client, tenant, email=f"temp-{tenant['slug']}@example.com", role="viewer"
    )
    assert (await client.get("/api/v1/vms", headers=viewer["headers"])).status_code == 200

    removed = await client.delete(
        f"/api/v1/organizations/{tenant['organization_id']}/members/{viewer['membership_id']}",
        headers=tenant["headers"],
    )
    assert removed.status_code == 200
    assert (await client.get("/api/v1/vms", headers=viewer["headers"])).status_code == 404
