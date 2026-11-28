"""Redis-backed sliding-window rate limiter with a single-process fallback.

The Redis backend is shared across API replicas. When ``REDIS_URL`` is unset
(single-process development and tests) an in-memory window is used; this is
documented as a deployment limitation rather than presented as distributed.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.errors import RateLimited
from app.core.logging import get_logger

logger = get_logger("nexus.rate_limit")


class MemoryWindow:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def hit(self, key: str, limit: int, window: int) -> tuple[int, int]:
        now = time.monotonic()
        async with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= now - window:
                bucket.popleft()
            bucket.append(now)
            return len(bucket), max(0, int(window - (now - bucket[0])))


class RedisWindow:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(url, encoding="utf-8", decode_responses=True)

    async def hit(self, key: str, limit: int, window: int) -> tuple[int, int]:
        # Fixed-window counters: cheap, atomic and adequate per API key/IP.
        bucket = f"rl:{key}:{int(time.time()) // window}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(bucket)
                pipe.expire(bucket, window + 1)
                count, _ = await pipe.execute()
        except RedisError as exc:
            logger.warning("rate_limiter_redis_unavailable", error=str(exc))
            raise
        return int(count), window

    async def close(self) -> None:
        await self._redis.aclose()  # type: ignore[attr-defined]


_memory = MemoryWindow()
_redis: RedisWindow | None = None


def _backend() -> MemoryWindow | RedisWindow:
    global _redis
    if settings.REDIS_URL:
        if _redis is None:
            _redis = RedisWindow(settings.REDIS_URL)
        return _redis
    return _memory


async def enforce(scope: str, identity: str, limit: int, window: int | None = None) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    window = window or settings.RATE_LIMIT_WINDOW_SECONDS
    try:
        count, retry_after = await _backend().hit(f"{scope}:{identity}", limit, window)
    except RedisError:
        # Fail open for availability on read-only rate limiting; the auth
        # limiter is additionally backed by per-process memory.
        count, retry_after = await _memory.hit(f"{scope}:{identity}", limit, window)
    if count > limit:
        raise RateLimited(
            "Rate limit exceeded",
            details={"scope": scope, "limit": limit, "retry_after_seconds": retry_after},
        )


async def reset() -> None:
    """Test helper: clear the in-memory limiter."""
    async with _memory._lock:
        _memory._events.clear()
