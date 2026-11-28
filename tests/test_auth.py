"""Authentication and session security tests."""

from __future__ import annotations

from app.core.config import settings
from tests.conftest import register_tenant, settings_override


async def test_register_login_and_me(client):
    tenant = await register_tenant(client, slug="acme-auth", email="owner@acme-auth.dev")

    response = await client.get("/api/v1/auth/me", headers=tenant["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "owner@acme-auth.dev"
    assert body["role"] == "org_owner"
    assert "vm:create" in body["permissions"]
    assert body["memberships"][0]["organization_id"] == tenant["organization_id"]
    assert "hashed_password" not in body


async def test_weak_password_rejected(client):
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "weak@example.com", "password": "password", "full_name": "Weak"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_duplicate_registration_conflicts(client):
    payload = {
        "email": "dupe@example.com",
        "password": "NexusTest123!",
        "full_name": "Dupe",
    }
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    second = await client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


async def test_refresh_rotation_and_reuse_detection(client):
    tenant = await register_tenant(client)
    first = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tenant["refresh_token"]}
    )
    assert first.status_code == 200
    rotated = first.json()["refresh_token"]
    assert rotated != tenant["refresh_token"]

    reused = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tenant["refresh_token"]}
    )
    assert reused.status_code == 401

    # Reuse revokes the whole token family, including the rotated token.
    after = await client.post("/api/v1/auth/refresh", json={"refresh_token": rotated})
    assert after.status_code == 401


async def test_logout_revokes_access_token(client):
    tenant = await register_tenant(client)
    logout = await client.post("/api/v1/auth/logout", headers=tenant["headers"])
    assert logout.status_code == 200

    response = await client.get("/api/v1/auth/me", headers=tenant["headers"])
    assert response.status_code == 401


async def test_password_reset_flow(client):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "reset@example.com",
            "password": "OldPassword123",
            "full_name": "Reset User",
        },
    )
    request = await client.post(
        "/api/v1/auth/password-reset/request", json={"email": "reset@example.com"}
    )
    assert request.status_code == 200
    token = request.json()["reset_token"]
    assert token

    confirm = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "NewPassword123"},
    )
    assert confirm.status_code == 200

    old = await client.post(
        "/api/v1/auth/login",
        json={"email": "reset@example.com", "password": "OldPassword123"},
    )
    assert old.status_code == 401
    new = await client.post(
        "/api/v1/auth/login",
        json={"email": "reset@example.com", "password": "NewPassword123"},
    )
    assert new.status_code == 200


async def test_password_reset_unknown_email_is_indistinguishable(client):
    response = await client.post(
        "/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"}
    )
    assert response.status_code == 200
    assert response.json()["reset_token"] is None


async def test_api_key_scopes_are_enforced(client, vm_payload):
    tenant = await register_tenant(client)
    created = await client.post(
        f"/api/v1/organizations/{tenant['organization_id']}/api-keys",
        headers=tenant["headers"],
        json={"name": "read-only", "scopes": ["vm:read"]},
    )
    assert created.status_code == 201, created.text
    key = created.json()["key"]

    headers = {
        "X-API-Key": key,
        "X-Organization-Id": str(tenant["organization_id"]),
    }
    assert (await client.get("/api/v1/vms", headers=headers)).status_code == 200

    denied = await client.post("/api/v1/vms", headers=headers, json=vm_payload)
    assert denied.status_code == 403
    assert denied.json()["error"]["details"]["required_permission"] == "vm:create"

    # The same key cannot be used against another tenant.
    other = await register_tenant(client)
    mismatch = await client.get(
        "/api/v1/vms",
        headers={
            "X-API-Key": key,
            "X-Organization-Id": str(other["organization_id"]),
        },
    )
    assert mismatch.status_code == 403


async def test_auth_rate_limit(client):
    previous = settings_override(AUTH_RATE_LIMIT_PER_MINUTE=2, RATE_LIMIT_ENABLED=True)
    try:
        from app.core.rate_limit import reset

        await reset()
        payload = {"email": "limited@example.com", "password": "WrongPassword123"}
        assert (await client.post("/api/v1/auth/login", json=payload)).status_code == 401
        assert (await client.post("/api/v1/auth/login", json=payload)).status_code == 401
        third = await client.post("/api/v1/auth/login", json=payload)
        assert third.status_code == 429
        assert third.json()["error"]["code"] == "rate_limited"
    finally:
        for key, value in previous.items():
            setattr(settings, key, value)


async def test_sessions_are_listed_and_revocable(client):
    tenant = await register_tenant(client)
    sessions = await client.get("/api/v1/auth/sessions", headers=tenant["headers"])
    assert sessions.status_code == 200
    assert len(sessions.json()) == 1

    revoked = await client.delete("/api/v1/auth/sessions", headers=tenant["headers"])
    assert revoked.status_code == 200
    assert "1" in revoked.json()["message"]


async def test_unauthenticated_requests_are_rejected(client):
    response = await client.get("/api/v1/vms")
    assert response.status_code == 401
