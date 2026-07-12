"""Unit tests for RateLimiter Protocol and TokenBucketLimiter."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import RateLimitExceeded
from pipeflow_mcp.middleware import RateLimiter, RateLimitMiddleware, TokenBucketLimiter


class TestTokenBucketLimiter:
    """TokenBucketLimiter implements the RateLimiter Protocol."""

    def test_satisfies_protocol(self) -> None:
        limiter = TokenBucketLimiter(60.0)
        assert isinstance(limiter, RateLimiter)

    def test_acquire_within_budget(self) -> None:
        limiter = TokenBucketLimiter(10.0)
        # First call should always succeed (bucket starts full)
        limiter.acquire("tool_a")

    def test_acquire_exceeds_budget(self) -> None:
        limiter = TokenBucketLimiter(2.0)
        limiter.acquire("tool_a")
        limiter.acquire("tool_a")
        # Third call within the same instant should fail
        with pytest.raises(RateLimitExceeded):
            limiter.acquire("tool_a")

    def test_separate_keys_have_separate_buckets(self) -> None:
        limiter = TokenBucketLimiter(1.0)
        limiter.acquire("tool_a")
        # tool_b has its own bucket, should succeed
        limiter.acquire("tool_b")

    def test_disabled_rate(self) -> None:
        limiter = TokenBucketLimiter(0.0)
        # Should never raise, even with many calls
        for _ in range(100):
            limiter.acquire("tool_a")

    def test_token_refill_over_time(self) -> None:
        limiter = TokenBucketLimiter(60.0)
        limiter.acquire("tool_a")
        # Manually advance the bucket timestamp to simulate time passing
        tokens, last = limiter._buckets["tool_a"]
        # Simulate 1 second passing (should refill 1 token at 60/min)
        limiter._buckets["tool_a"] = (tokens, last - 1.0)
        # Should succeed after refill
        limiter.acquire("tool_a")


class TestRateLimitMiddlewareWithLimiter:
    """RateLimitMiddleware accepts a custom RateLimiter."""

    @pytest.mark.asyncio
    async def test_default_limiter(self) -> None:
        mw = RateLimitMiddleware(calls_per_minute=60)
        # Should not raise
        await mw.before(None, "tool_a")

    @pytest.mark.asyncio
    async def test_custom_limiter(self) -> None:
        limiter = TokenBucketLimiter(1.0)
        mw = RateLimitMiddleware(limiter=limiter)
        await mw.before(None, "tool_a")
        # Second call should fail
        with pytest.raises(RateLimitExceeded):
            await mw.before(None, "tool_a")

    @pytest.mark.asyncio
    async def test_custom_limiter_protocol(self) -> None:
        """Any RateLimiter implementation can be injected."""

        class FixedLimiter:
            """A limiter that always allows exactly N calls then rejects."""

            def __init__(self, max_calls: int) -> None:
                self._count = 0
                self._max = max_calls

            def acquire(self, key: str) -> None:
                self._count += 1
                if self._count > self._max:
                    raise RateLimitExceeded("limit exceeded")

        limiter = FixedLimiter(2)
        assert isinstance(limiter, RateLimiter)
        mw = RateLimitMiddleware(limiter=limiter)
        await mw.before(None, "tool_a")
        await mw.before(None, "tool_a")
        with pytest.raises(RateLimitExceeded):
            await mw.before(None, "tool_a")
