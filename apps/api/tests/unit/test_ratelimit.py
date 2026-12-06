"""The limiter must keep limiting when Redis is unreachable (ADR 0009)."""

import asyncio

import pytest

from app.errors import ApiError
from app.ratelimit import RateLimiter


def test_falls_back_to_process_memory_when_redis_is_down(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario() -> list[int]:
        limiter = RateLimiter("redis://127.0.0.1:1/0")  # nothing listens on port 1
        outcomes = []
        for _ in range(4):
            try:
                await limiter.check("login", "someone", limit=2, window_s=60)
                outcomes.append(200)
            except ApiError as error:
                outcomes.append(error.status_code)
                assert error.details is not None and error.details["retry_after_s"] >= 1  # type: ignore[call-overload]
        await limiter.check("login", "someone-else", limit=2, window_s=60)
        await limiter.close()
        return outcomes

    assert asyncio.run(scenario()) == [200, 200, 429, 429]
    assert "fell back to process memory" in caplog.text


def test_memory_window_resets() -> None:
    limiter = RateLimiter("redis://127.0.0.1:1/0")
    assert limiter._hit_memory("k", window_s=60)[0] == 1
    assert limiter._hit_memory("k", window_s=60)[0] == 2
    limiter._memory["k"] = (5, 0.0)  # a window that ended long ago
    assert limiter._hit_memory("k", window_s=60)[0] == 1
