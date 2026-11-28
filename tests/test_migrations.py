"""Alembic migration test: a fresh database must reach head with all tables."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, inspect

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_migrations_upgrade_head_on_fresh_database():
    with tempfile.TemporaryDirectory() as directory:
        database = Path(directory) / "migration.db"
        url = f"sqlite+aiosqlite:///{database.as_posix()}"
        env = {
            **os.environ,
            "DATABASE_URL": url,
            "ENVIRONMENT": "test",
            "SECRET_KEY": "migration-test-secret",
        }
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=PROJECT_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert result.returncode == 0, result.stderr

        engine = create_engine(f"sqlite:///{database.as_posix()}")
        try:
            inspector = inspect(engine)
            tables = set(inspector.get_table_names())
        finally:
            engine.dispose()

        assert "alembic_version" in tables
        for expected in (
            "users",
            "organizations",
            "memberships",
            "roles",
            "permissions",
            "virtual_machines",
            "compute_nodes",
            "quotas",
            "resource_reservations",
            "provisioning_jobs",
            "job_attempts",
            "lifecycle_transitions",
            "networks",
            "subnets",
            "ip_allocations",
            "volumes",
            "snapshots",
            "audit_events",
            "idempotency_records",
            "reconciliation_runs",
            "reconciliation_issues",
            "outbox_events",
            "simulated_instances",
        ):
            assert expected in tables, f"missing table {expected}"
