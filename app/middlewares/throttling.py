"""
throttling.py — Rate limiting and flood protection middlewares.
Implements token bucket and sliding window algorithms.
"""
import time
import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class TokenBucket:
    """Token bucket for rate limiting."""
    capacity: int
    refill_rate: float  # tokens per second
    tokens: float = field(init=False)
    last_refill: float = field(init=False)

    def __post_init__(self):
        self.tokens = float(self.capacity)
        self.last_refill = time.time()

    def consume(self, tokens: int = 1) -> bool:
        """Try to consume tokens. Returns True if successful."""
        self._refill()
        if self.tokens >= tokens:
            self.tokens -= tokens
            return True
        return False

    def _refill(self):
        now = time.time()
        elapsed = now - self.last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self.last_refill = now

    def available(self) -> int:
        """Get available tokens."""
        self._refill()
        return int(self.tokens)


class RateLimiter:
    """
    Per-user rate limiter using token bucket.
    Limits requests per time window (default: per minute).
    """

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: Dict[int, TokenBucket] = {}
        self._lock = asyncio.Lock()

    async def check(self, user_id: int, cost: int = 1) -> bool:
        """
        Check if request is allowed.
        Returns True if allowed, False if rate limited.
        """
        async with self._lock:
            if user_id not in self._buckets:
                self._buckets[user_id] = TokenBucket(
                    capacity=self.max_requests,
                    refill_rate=self.max_requests / self.window_seconds
                )

            bucket = self._buckets[user_id]
            allowed = bucket.consume(cost)

            if not allowed:
                logger.warning(f"Rate limit exceeded for user {user_id}")

            return allowed

    async def reset(self, user_id: int):
        """Reset rate limit for user (admin action)."""
        async with self._lock:
            if user_id in self._buckets:
                del self._buckets[user_id]

    def get_remaining(self, user_id: int) -> int:
        """Get remaining requests for user."""
        if user_id in self._buckets:
            return self._buckets[user_id].available()
        return self.max_requests


class FloodLimiter:
    """
    Per-second flood limiter using sliding window.
    Prevents burst messages (default: 5 messages/second).
    """

    def __init__(self, max_per_second: int = 5):
        self.max_per_second = max_per_second
        self._requests: Dict[int, list] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def check(self, user_id: int) -> bool:
        """
        Check if message is allowed (not flooding).
        Returns True if allowed, False if flooding detected.
        """
        async with self._lock:
            now = time.time()
            window_start = now - 1.0  # 1 second window

            # Clean old requests
            self._requests[user_id] = [
                ts for ts in self._requests[user_id] if ts > window_start
            ]

            # Check limit
            if len(self._requests[user_id]) >= self.max_per_second:
                logger.warning(f"Flood detected for user {user_id}")
                return False

            # Add current request
            self._requests[user_id].append(now)
            return True

    async def reset(self, user_id: int):
        """Reset flood limit for user."""
        async with self._lock:
            if user_id in self._requests:
                del self._requests[user_id]


class SlidingWindowRateLimiter:
    """
    More precise sliding window rate limiter.
    Uses Redis-style sorted set approach (in-memory).
    """

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._windows: Dict[int, list] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def check(self, user_id: int, cost: int = 1) -> bool:
        async with self._lock:
            now = time.time()
            window_start = now - self.window_seconds

            # Clean expired entries
            self._windows[user_id] = [
                (ts, cnt) for ts, cnt in self._windows[user_id] if ts > window_start
            ]

            # Count current requests in window
            current_count = sum(cnt for _, cnt in self._windows[user_id])

            if current_count + cost > self.max_requests:
                return False

            # Add current request
            self._windows[user_id].append((now, cost))
            return True

    def get_retry_after(self, user_id: int) -> Optional[float]:
        """Get seconds until next request allowed."""
        if user_id not in self._windows:
            return None

        now = time.time()
        window_start = now - self.window_seconds
        valid = [(ts, cnt) for ts, cnt in self._windows[user_id] if ts > window_start]

        if not valid:
            return None

        # Oldest request in window determines when slot frees
        oldest_ts = min(ts for ts, _ in valid)
        return max(0, oldest_ts + self.window_seconds - now)


# Convenience instances
rate_limiter = RateLimiter()
flood_limiter = FloodLimiter()