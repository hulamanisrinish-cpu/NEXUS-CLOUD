"""Local micro-benchmark for the control-plane API.

Requires no external services: it boots the app against a temporary SQLite database
with the mock provider and measures request latency through the HTTP layer.

    python scripts/benchmark.py

Numbers depend entirely on the machine it runs on. Report them with the CPU model and
the commit they were measured on; never compare them across different hardware.
"""

from __future__ import annotations

import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TMP = Path(tempfile.mkdtemp(prefix="nexus-bench-"))
os.environ.update(
    ENVIRONMENT="test",
    SECRET_KEY="benchmark-secret-key",
    LOG_JSON="false",
    AUTO_CREATE_SCHEMA="true",
    PROVISIONING_MODE="inline",
    PROVISIONING_RETRY_BASE_SECONDS="0",
    PROVIDER="mock",
    RATE_LIMIT_ENABLED="false",
    DATABASE_URL=f"sqlite+aiosqlite:///{TMP / 'bench.db'}",
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
    return ordered[index]


def summarise(label: str, samples: list[float]) -> None:
    print(
        f"{label:<34} n={len(samples):<4} "
        f"p50={statistics.median(samples) * 1000:7.2f} ms  "
        f"p95={percentile(samples, 0.95) * 1000:7.2f} ms  "
        f"max={max(samples) * 1000:7.2f} ms"
    )


def main() -> None:
    print(f"host: {platform.processor() or platform.machine()} | python {platform.python_version()}")
    print("database: sqlite (file), provider: mock, worker: inline\n")

    with TestClient(app) as client:
        email = "bench@example.com"
        password = "BenchmarkPass123!"
        register = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": password,
                "full_name": "Bench",
                "organization_name": "Bench Org",
                "organization_slug": "bench-org",
            },
        )
        assert register.status_code == 201, register.text
        login = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()
        headers = {"authorization": f"Bearer {login['access_token']}"}

        # Promote to platform admin so compute nodes can be registered.
        import asyncio

        async def promote() -> None:
            async with AsyncSessionLocal() as session:
                user = (await session.execute(select(User).where(User.email == email))).scalar_one()
                user.is_superuser = True
                await session.commit()

        asyncio.run(promote())
        me = client.get("/api/v1/auth/me", headers=headers).json()
        org_id = me["memberships"][0]["organization_id"]
        headers = {"authorization": f"Bearer {login['access_token']}", "X-Organization-Id": str(org_id)}

        for index in range(3):
            response = client.post(
                "/api/v1/compute-nodes",
                headers=headers,
                json={
                    "name": f"bench-node-{index}",
                    "region": "eu-central",
                    "availability_zone": "az-1",
                    "total_vcpu": 64,
                    "total_memory_mb": 262144,
                    "total_storage_gb": 4000,
                },
            )
            assert response.status_code == 201, response.text

        # --- scheduler preview -------------------------------------------------
        payload = {"vcpu": 4, "memory_mb": 8192, "disk_gb": 80, "region": "eu-central", "availability_zone": "az-1"}
        preview_samples: list[float] = []
        for _ in range(200):
            started = time.perf_counter()
            response = client.post("/api/v1/scheduler/preview", headers=headers, json=payload)
            preview_samples.append(time.perf_counter() - started)
            assert response.status_code == 200, response.text
        summarise("POST /scheduler/preview (4 strategies)", preview_samples)

        # --- reads -------------------------------------------------------------
        for path, label in (
            ("/api/v1/vms?page_size=50", "GET /vms (page 50)"),
            ("/api/v1/dashboard/summary", "GET /dashboard/summary"),
            ("/api/v1/jobs?page_size=50", "GET /jobs (page 50)"),
        ):
            samples: list[float] = []
            for _ in range(100):
                started = time.perf_counter()
                response = client.get(path, headers=headers)
                samples.append(time.perf_counter() - started)
                assert response.status_code == 200, response.text
            summarise(label, samples)

        # --- writes ------------------------------------------------------------
        create_samples: list[float] = []
        for index in range(30):
            started = time.perf_counter()
            response = client.post(
                "/api/v1/vms",
                headers={**headers, "Idempotency-Key": f"bench-key-{index:03d}"},
                json={"name": f"bench-vm-{index}", "vcpu": 2, "memory_mb": 2048, "disk_gb": 20},
            )
            create_samples.append(time.perf_counter() - started)
            assert response.status_code == 201, response.text
        summarise("POST /vms (create + enqueue)", create_samples)

        # --- idempotent replay -------------------------------------------------
        replay_samples: list[float] = []
        for _ in range(50):
            started = time.perf_counter()
            response = client.post(
                "/api/v1/vms",
                headers={**headers, "Idempotency-Key": "bench-key-000"},
                json={"name": "bench-vm-0", "vcpu": 2, "memory_mb": 2048, "disk_gb": 20},
            )
            replay_samples.append(time.perf_counter() - started)
            assert response.status_code == 201, response.text
            assert response.json()["idempotent_replay"] is True
        summarise("POST /vms idempotent replay", replay_samples)

    print("\nNotes: latency measured through TestClient (in-process ASGI), single process,")
    print("SQLite storage, no network hop, mock provider. Not a production capacity claim.")


if __name__ == "__main__":
    main()
