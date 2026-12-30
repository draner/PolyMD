"""Thread-safe in-memory anti-bruteforce lockout and sliding-window rate limiter."""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from polymd.auth.models import RateLimitResult

DEFAULT_LOCKOUT_MAX_FAILURES = 5
DEFAULT_LOCKOUT_COOLDOWN_SECONDS = 900.0
DEFAULT_LOGIN_RATE_LIMIT: tuple[int, float] = (10, 60.0)
DEFAULT_QUIZ_RATE_LIMIT: tuple[int, float] = (20, 60.0)
DEFAULT_WEBHOOK_RATE_LIMIT: tuple[int, float] = (30, 60.0)


class LoginLockout:
    """Thread-safe per-key consecutive-failure lockout with cooldown expiry."""

    def __init__(
        self,
        max_failures: int = DEFAULT_LOCKOUT_MAX_FAILURES,
        cooldown_seconds: float = DEFAULT_LOCKOUT_COOLDOWN_SECONDS,
        *,
        now_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_failures < 1:
            raise ValueError("max_failures must be at least 1.")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive.")
        self._max_failures = max_failures
        self._cooldown_seconds = cooldown_seconds
        self._now_fn = now_fn
        self._lock = threading.Lock()
        self._failures: dict[str, int] = {}
        self._locked_until: dict[str, float] = {}

    def _prune_expired_locked(self, key: str, now: float) -> float | None:
        locked_until = self._locked_until.get(key)
        if locked_until is not None and now >= locked_until:
            self._locked_until.pop(key, None)
            self._failures.pop(key, None)
            return None
        return locked_until

    def check(self, key: str) -> RateLimitResult:
        """Return whether ``key`` is currently permitted to attempt login."""
        with self._lock:
            now = self._now_fn()
            locked_until = self._prune_expired_locked(key, now)
            if locked_until is not None:
                retry_after = max(1, math.ceil(locked_until - now))
                return RateLimitResult(allowed=False, retry_after_seconds=retry_after)
            return RateLimitResult(allowed=True, retry_after_seconds=0)

    def record_failure(self, key: str) -> RateLimitResult:
        """Record a failed login attempt for ``key`` and lock out if threshold is reached."""
        with self._lock:
            now = self._now_fn()
            locked_until = self._prune_expired_locked(key, now)
            if locked_until is not None:
                retry_after = max(1, math.ceil(locked_until - now))
                return RateLimitResult(allowed=False, retry_after_seconds=retry_after)

            count = self._failures.get(key, 0) + 1
            if count >= self._max_failures:
                self._failures.pop(key, None)
                self._locked_until[key] = now + self._cooldown_seconds
                retry_after = max(1, math.ceil(self._cooldown_seconds))
                return RateLimitResult(allowed=False, retry_after_seconds=retry_after)

            self._failures[key] = count
            return RateLimitResult(allowed=True, retry_after_seconds=0)

    def reset(self, key: str) -> None:
        """Clear accumulated failures and any active lockout for ``key``."""
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window request rate limiter."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        *,
        now_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be at least 1.")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive.")
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._now_fn = now_fn
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check_and_record(self, key: str) -> RateLimitResult:
        """Check whether ``key`` has quota remaining and record the hit if allowed."""
        with self._lock:
            now = self._now_fn()
            cutoff = now - self._window_seconds
            bucket = self._hits.get(key)
            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self._max_requests:
                retry_after = max(1, math.ceil((bucket[0] + self._window_seconds) - now))
                return RateLimitResult(allowed=False, retry_after_seconds=retry_after)

            bucket.append(now)
            return RateLimitResult(allowed=True, retry_after_seconds=0)
