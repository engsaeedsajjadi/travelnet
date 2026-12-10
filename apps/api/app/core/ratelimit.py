"""Fixed-window rate limiting backed by Redis."""

from __future__ import annotations

from functools import lru_cache

import redis

from app.core.config import get_settings
from app.core.errors import RateLimited


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, decode_responses=True)


def hit(key: str, limit: int, window_seconds: int) -> None:
    """Count one hit for ``key``; raise ``RateLimited`` once ``limit`` is exceeded."""
    r = get_redis()
    full_key = f"rl:{key}"
    pipe = r.pipeline()
    pipe.incr(full_key)
    pipe.expire(full_key, window_seconds, nx=True)
    count, _ = pipe.execute()
    if int(count) > limit:
        ttl = r.ttl(full_key)
        raise RateLimited(
            "Too many requests, try again later",
            details={"retry_after_seconds": max(int(ttl), 1)},
        )
