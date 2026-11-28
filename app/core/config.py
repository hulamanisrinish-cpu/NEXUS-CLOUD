"""Application configuration.

All runtime behaviour is driven by environment variables so the same image can
run as an API process, a Celery worker or a one-off migration container.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
ProvisioningMode = Literal["inline", "celery"]
ProviderName = Literal["mock", "proxmox"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )

    # ------------------------------------------------------------------ app
    PROJECT_NAME: str = "NEXUS CLOUD"
    VERSION: str = "1.0.0"
    ENVIRONMENT: Environment = "development"
    DESCRIPTION: str = (
        "Distributed multi-tenant cloud infrastructure management and virtual machine "
        "orchestration platform."
    )
    API_V1_STR: str = "/api/v1"
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:8080"]

    # -------------------------------------------------------------- security
    SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "nexus-cloud"
    JWT_AUDIENCE: str = "nexus-cloud-api"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 10
    PASSWORD_RESET_TOKEN_MINUTES: int = 30
    # Comma separated list of internal IPs/CIDRs trusted to set X-Forwarded-For.
    TRUSTED_PROXIES: list[str] = ["127.0.0.1", "::1"]
    METRICS_TOKEN: str = ""
    EXPOSE_RESET_TOKEN: bool = False

    # -------------------------------------------------------------- database
    DATABASE_URL: str = "sqlite+aiosqlite:///./nexus.db"
    AUTO_CREATE_SCHEMA: bool = True
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_TIMEOUT: int = 30
    SLOW_QUERY_MS: int = 500

    # ----------------------------------------------------------------- redis
    REDIS_URL: str = ""
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 240
    AUTH_RATE_LIMIT_PER_MINUTE: int = 10
    RATE_LIMIT_WINDOW_SECONDS: int = 60

    # ------------------------------------------------------------ provisioning
    PROVISIONING_MODE: ProvisioningMode = "inline"
    PROVISIONING_MAX_ATTEMPTS: int = 3
    PROVISIONING_RETRY_BASE_SECONDS: int = 2
    PROVISIONING_JOB_TIMEOUT_SECONDS: int = 300
    WORKER_POLL_INTERVAL_SECONDS: float = 1.0
    WORKER_ID: str = "worker-1"

    # ---------------------------------------------------------------- celery
    CELERY_BROKER_URL: str = "amqp://nexus:nexus@localhost:5672//"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # -------------------------------------------------------------- provider
    PROVIDER: ProviderName = "mock"
    PROXMOX_API_URL: str = ""
    PROXMOX_TOKEN_ID: str = ""
    PROXMOX_TOKEN_SECRET: str = ""
    PROXMOX_NODE: str = "pve"
    PROXMOX_VERIFY_TLS: bool = True
    PROVIDER_TIMEOUT_SECONDS: float = 20.0
    PROVIDER_MAX_RETRIES: int = 2
    # Deterministic mock provider knobs. Defaults never fail and never sleep.
    MOCK_PROVIDER_LATENCY_MS: int = 0
    MOCK_PROVIDER_FAIL_RATE: float = 0.0
    MOCK_PROVIDER_NODE_PREFIX: str = "mock-node"

    # -------------------------------------------------------------- scheduler
    # Capacity may be oversubscribed only when this is > 1.0 and explicitly set.
    CPU_OVERSUBSCRIPTION_FACTOR: float = 1.0
    MEMORY_OVERSUBSCRIPTION_FACTOR: float = 1.0
    SCHEDULER_WEIGHT_CPU: float = 0.35
    SCHEDULER_WEIGHT_MEMORY: float = 0.35
    SCHEDULER_WEIGHT_STORAGE: float = 0.15
    SCHEDULER_WEIGHT_LOAD: float = 0.15
    SCHEDULER_STRATEGY: str = "resource_aware"
    RESERVATION_TTL_MINUTES: int = 15

    # ----------------------------------------------------------- reconciliation
    RECONCILE_AUTOHEAL_STATE: bool = False
    RECONCILE_DELETE_UNEXPECTED: bool = False

    # ------------------------------------------------------------ observability
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = True
    TRACING_ENABLED: bool = False
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""
    OTEL_SERVICE_NAME: str = "nexus-cloud-api"

    # --------------------------------------------------------------- bootstrap
    BOOTSTRAP_ADMIN_EMAIL: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""
    DEMO_SEED: bool = False

    @field_validator("SECRET_KEY")
    @classmethod
    def _secret_key(cls, value: str, info) -> str:  # noqa: ANN001
        if value:
            return value
        environment = (info.data or {}).get("ENVIRONMENT", "development")
        if environment == "production":
            raise ValueError(
                "SECRET_KEY must be set in production; no default secret is permitted."
            )
        return "dev-only-insecure-secret-change-me"

    @field_validator("CORS_ORIGINS", "TRUSTED_PROXIES", mode="before")
    @classmethod
    def _split_csv(cls, value):  # noqa: ANN001, ANN206
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_test(self) -> bool:
        return self.ENVIRONMENT == "test"

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def generate_secret_hint() -> str:
    """Convenience for operators generating a fresh SECRET_KEY."""
    return secrets.token_urlsafe(48)
