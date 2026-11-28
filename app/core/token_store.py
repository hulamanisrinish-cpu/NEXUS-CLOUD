"""Access-token denylist used for immediate logout/revocation.

Backed by Redis when configured (shared across replicas). Without Redis a
process-local store is used; that limitation is documented in docs/SECURITY.md.
A Redis failure raises, so authentication fails closed rather than trusting a
token it could not verify.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings


class TokenStoreUnavailable(Exception):
    """Raised when revocation state cannot be checked."""


_local: dict[str, float] = {}
_redis: Redis | None = None


def _client() -> Redis | None:
    global _redis
    if not settings.REDIS_URL:
        return None
    if _redis is None:
        _redis = Redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
    return _redis


def _key(jti: str) -> str:
    return f"nexus:denylist:{jti}"


async def revoke(jti: str, expires_at: datetime) -> None:
    ttl = max(1, int((expires_at - datetime.now(UTC)).total_seconds()))
    client = _client()
    if client is None:
        _local[jti] = time.time() + ttl
        return
    try:
        await client.setex(_key(jti), ttl, "1")
    except RedisError as exc:
        raise TokenStoreUnavailable("Token revocation store unavailable") from exc


async def is_revoked(jti: str) -> bool:
    client = _client()
    if client is None:
        expiry = _local.get(jti)
        if expiry is None:
            return False
        if expiry <= time.time():
            _local.pop(jti, None)
            return False
        return True
    try:
        return bool(await client.exists(_key(jti)))
    except RedisError as exc:
        raise TokenStoreUnavailable("Token revocation store unavailable") from exc


async def clear_local() -> None:
    _local.clear()
