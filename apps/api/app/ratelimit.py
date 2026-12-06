"""Fixed-window rate limiter for the public auth routes (ADR 0009).

Counters live in Redis. If Redis cannot be reached the limiter keeps working from process
memory and logs the failure: limits become per-process, but they never switch off.
"""

import logging
import time
from functools import lru_cache

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.config import get_settings
from app.errors import ApiError

log = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self, redis_url: str) -> None:
        self._redis = redis.from_url(redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
        self._memory: dict[str, tuple[int, float]] = {}

    async def _hit_redis(self, key: str, window_s: int) -> tuple[int, int]:
        count = int(await self._redis.incr(key))
        if count == 1:
            await self._redis.expire(key, window_s)
        ttl = int(await self._redis.ttl(key))
        return count, ttl if ttl > 0 else window_s

    def _hit_memory(self, key: str, window_s: int) -> tuple[int, int]:
        now = time.monotonic()
        count, resets_at = self._memory.get(key, (0, now + window_s))
        if now >= resets_at:
            count, resets_at = 0, now + window_s
        self._memory[key] = (count + 1, resets_at)
        return count + 1, max(1, int(resets_at - now))

    async def check(self, scope: str, subject: str, limit: int, window_s: int) -> None:
        """Count one attempt. Raises 429 once the limit for this window is passed."""
        key = f"forge:ratelimit:{scope}:{subject}"
        try:
            count, retry_after = await self._hit_redis(key, window_s)
        except (RedisError, OSError) as exc:
            log.error("rate limiter fell back to process memory: %s", type(exc).__name__)
            count, retry_after = self._hit_memory(key, window_s)
        if count > limit:
            raise ApiError(
                429,
                "rate_limited",
                "Too many attempts. Please wait and try again.",
                {"retry_after_s": retry_after},
            )

    async def close(self) -> None:
        await self._redis.aclose()


@lru_cache
def get_rate_limiter() -> RateLimiter:
    return RateLimiter(get_settings().redis_url)
