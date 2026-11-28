"""Multi-tenant isolation tests."""

from __future__ import annotations

from tests.conftest import create_node, create_superuser, register_tenant


async def test_cross_tenant_resource_isolation(client, vm_payload):
    await create_node()
    alpha = await register_tenant(client, slug="alpha", email="owner@alpha.dev", org_name="Alpha")
    beta = await register_tenant(client, slug="beta", email="owner@beta.dev", org_name="Beta")

    created = await client.post("/api/v1/vms", headers=alpha["headers"], json=vm_payload)
    assert created.status_code == 201, created.text
    vm_id = created.json()["virtual_machines"][0]["id"]

    # Alpha can read it.
    assert (
        await client.get(f"/api/v1/vms/{vm_id}", headers=alpha["headers"])
    ).status_code == 200

    # Beta cannot, and receives 404 rather than 403 to avoid leaking existence.
    cross = await client.get(f"/api/v1/vms/{vm_id}", headers=beta["headers"])
    assert cross.status_code == 404

    # Beta cannot adopt Alpha's organization by changing the header.
    spoof = await client.get(
        f"/api/v1/vms/{vm_id}",
        headers={
            "Authorization": beta["headers"]["Authorization"],
            "X-Organization-Id": str(alpha["organization_id"]),
        },
    )
    assert spoof.status_code == 404

    # Beta's listing is empty.
    listing = await client.get("/api/v1/vms", headers=beta["headers"])
    assert listing.status_code == 200
    assert listing.json()["meta"]["total"] == 0


async def test_cross_tenant_organization_access(client):
    alpha = await register_tenant(client, slug="alpha-org", email="a@example.com")
    beta = await register_tenant(client, slug="beta-org", email="b@example.com")

    response = await client.get(
        f"/api/v1/organizations/{alpha['organization_id']}", headers=beta["headers"]
    )
    assert response.status_code == 404

    members = await client.get(
        f"/api/v1/organizations/{alpha['organization_id']}/members", headers=beta["headers"]
    )
    assert members.status_code == 404


async def test_cross_tenant_quota_and_audit_isolation(client):
    alpha = await register_tenant(client, slug="alpha-q", email="aq@example.com")
    beta = await register_tenant(client, slug="beta-q", email="bq@example.com")

    quota = (await client.get("/api/v1/quotas", headers=beta["headers"])).json()
    audit = (await client.get("/api/v1/audit-events", headers=beta["headers"])).json()
    assert quota["max_vms"] == 50
    for event in audit["items"]:
        assert event["organization_id"] == beta["organization_id"]
    assert audit["meta"]["total"] >= 1

    alpha_audit = (await client.get("/api/v1/audit-events", headers=alpha["headers"])).json()
    alpha_ids = {event["organization_id"] for event in alpha_audit["items"]}
    assert alpha_ids == {alpha["organization_id"]}


async def test_superuser_can_inspect_any_organization(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client, slug="gamma", email="owner@gamma.dev")
    admin = await create_superuser()

    created = await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)
    vm_id = created.json()["virtual_machines"][0]["id"]

    headers = {**admin["headers"], "X-Organization-Id": str(tenant["organization_id"])}
    response = await client.get(f"/api/v1/vms/{vm_id}", headers=headers)
    assert response.status_code == 200


async def test_user_in_multiple_orgs_must_select_one(client):
    tenant = await register_tenant(client, slug="first-org", email="multi@example.com")
    auth_only = {"Authorization": tenant["headers"]["Authorization"]}

    # Create a second organization owned by the same user.
    second = await client.post(
        "/api/v1/organizations", headers=auth_only, json={"name": "Second Org"}
    )
    assert second.status_code == 201

    response = await client.get("/api/v1/vms", headers=auth_only)
    assert response.status_code == 422
    assert "X-Organization-Id" in response.text
