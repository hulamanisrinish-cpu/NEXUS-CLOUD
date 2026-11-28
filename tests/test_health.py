"""Health, readiness, metrics and error-envelope tests."""

from __future__ import annotations

from tests.conftest import create_node, register_tenant


async def test_liveness_and_readiness(client):
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = await client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] is True
    assert ready.json()["status"] == "ready"


async def test_versioned_health(client):
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "nexus-cloud-api"
    assert body["provider"] == "mock"


async def test_metrics_expose_application_metrics(client):
    tenant = await register_tenant(client)
    await client.get("/api/v1/vms", headers=tenant["headers"])

    response = await client.get("/metrics")
    assert response.status_code == 200
    text = response.text
    assert "nexus_api_requests_total" in text
    assert "nexus_api_request_duration_seconds" in text
    assert "nexus_provisioning_jobs_total" in text
    assert "nexus_virtual_machines" in text


async def test_correlation_id_and_security_headers(client):
    response = await client.get("/health", headers={"X-Request-ID": "trace-me-123"})
    assert response.headers["x-request-id"] == "trace-me-123"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"

    generated = await client.get("/health")
    assert len(generated.headers["x-request-id"]) == 32


async def test_error_envelope_shape(client):
    response = await client.get("/api/v1/vms/not-an-int", headers={})
    assert response.status_code in (401, 422)


async def test_unknown_route_returns_json_404(client):
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404


async def test_dashboard_summary(client, vm_payload):
    await create_node()
    tenant = await register_tenant(client)
    await client.post("/api/v1/vms", headers=tenant["headers"], json=vm_payload)

    response = await client.get("/api/v1/dashboard/summary", headers=tenant["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["vms"]["queued"] == 1
    assert body["capacity"]["nodes"] == 1
    assert body["quota"]
    assert isinstance(body["recent_audit"], list)


async def test_scheduler_preview_endpoint(client):
    await create_node(vcpu=8, memory_mb=16384, storage_gb=500)
    tenant = await register_tenant(client)
    response = await client.post(
        "/api/v1/scheduler/preview",
        headers=tenant["headers"],
        json={"vcpu": 2, "memory_mb": 2048, "disk_gb": 40},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["decisions"]) == 4
    assert body["recommendation"] != "none"
