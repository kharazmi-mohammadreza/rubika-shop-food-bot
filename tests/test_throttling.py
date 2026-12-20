"""
test_throttling.py — Unit tests for rate limiting.
"""
import pytest
import time
from app.middlewares.throttling import RateLimiter, FloodLimiter


class TestRateLimiter:
    @pytest.mark.asyncio
    async def test_allows_within_limit(self):
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        for i in range(5):
            assert await limiter.check(123) is True

    @pytest.mark.asyncio
    async def test_blocks_over_limit(self):
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        for _ in range(3):
            assert await limiter.check(456) is True
        # 4th request should be blocked
        assert await limiter.check(456) is False

    @pytest.mark.asyncio
    async def test_per_user_isolation(self):
        limiter = RateLimiter(max_requests=2, window_seconds=60)
        assert await limiter.check(1) is True
        assert await limiter.check(1) is True
        assert await limiter.check(1) is False
        # Different user not affected
        assert await limiter.check(2) is True

    @pytest.mark.asyncio
    async def test_reset(self):
        limiter = RateLimiter(max_requests=2, window_seconds=60)
        await limiter.check(789)
        await limiter.check(789)
        assert await limiter.check(789) is False
        await limiter.reset(789)
        assert await limiter.check(789) is True

    def test_get_remaining(self):
        limiter = RateLimiter(max_requests=10, window_seconds=60)
        assert limiter.get_remaining(999) == 10


class TestFloodLimiter:
    @pytest.mark.asyncio
    async def test_allows_burst_within_limit(self):
        limiter = FloodLimiter(max_per_second=5)
        for _ in range(5):
            assert await limiter.check(42) is True
        # 6th within 1 second should be blocked
        assert await limiter.check(42) is False

    @pytest.mark.asyncio
    async def test_per_user_isolation(self):
        limiter = FloodLimiter(max_per_second=2)
        assert await limiter.check(1) is True
        assert await limiter.check(1) is True
        assert await limiter.check(1) is False
        assert await limiter.check(2) is True

    @pytest.mark.asyncio
    async def test_reset(self):
        limiter = FloodLimiter(max_per_second=1)
        await limiter.check(42)
        assert await limiter.check(42) is False
        await limiter.reset(42)
        assert await limiter.check(42) is True