"""Small, process-local guards used by the D19 web service.

Every class takes an injectable clock. Tests advance time instead of sleeping,
and production uses monotonic time. State is per process: run one uvicorn
worker. More workers would multiply the per-IP limit, the daily budget, and
the cache; README says so explicitly.
"""
from __future__ import annotations

import time
from collections import OrderedDict, deque
from datetime import date
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


class SlidingWindowLimiter:
    """At most `limit` accepted calls per key in any `window_seconds`."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> tuple[bool, float]:
        """Return (allowed, retry_after_seconds).

        An allowed call is recorded. A rejected call is not, so a client that
        keeps retrying cannot extend its own lockout.
        """
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        cutoff = now - self._window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= self._limit:
            return False, max(0.0, hits[0] + self._window - now)
        hits.append(now)
        return True, 0.0


class CircuitBreaker:
    """Stop calling a provider after repeated failures, then probe once."""

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 120.0,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive")
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._probe_in_flight = False

    def _remaining(self) -> float:
        if self._opened_at is None:
            return 0.0
        return max(0.0, self._opened_at + self._cooldown - self._clock())

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        return "open" if self._remaining() > 0 else "half-open"

    def allow(self) -> bool:
        """Reserve a call. In half-open state, exactly one probe is admitted."""
        if self._opened_at is None:
            return True
        if self._remaining() > 0:
            return False
        if self._probe_in_flight:
            return False
        self._probe_in_flight = True
        return True

    def retry_after(self) -> float:
        return self._remaining()

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None
        self._probe_in_flight = False

    def record_failure(self) -> None:
        now = self._clock()
        self._failures += 1
        if self._opened_at is not None:
            self._opened_at = now
            self._failures = 0
            self._probe_in_flight = False
        elif self._failures >= self._threshold:
            self._opened_at = now
            self._failures = 0


class TtlCache(Generic[T]):
    """Bounded LRU cache whose entries also expire by wall time."""

    def __init__(
        self,
        max_entries: int = 128,
        ttl_seconds: float = 3600.0,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._max = max_entries
        self._ttl = ttl_seconds
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, T]] = OrderedDict()

    def get(self, key: str) -> T | None:
        item = self._items.get(key)
        if item is None:
            return None
        expires_at, value = item
        if expires_at <= self._clock():
            del self._items[key]
            return None
        self._items.move_to_end(key)
        return value

    def set(self, key: str, value: T) -> None:
        expires_at = self._clock() + self._ttl
        self._items[key] = (expires_at, value)
        self._items.move_to_end(key)
        while len(self._items) > self._max:
            self._items.popitem(last=False)

    def __len__(self) -> int:
        return len(self._items)


class DailyBudget:
    """A process-local cap that resets on the local calendar date."""

    def __init__(
        self,
        limit: int,
        *,
        today: Callable[[], date] = date.today,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self._limit = limit
        self._today = today
        self._day: date | None = None
        self._used = 0

    def _roll(self) -> None:
        current = self._today()
        if current != self._day:
            self._day = current
            self._used = 0

    def consume(self) -> bool:
        self._roll()
        if self._used >= self._limit:
            return False
        self._used += 1
        return True

    @property
    def remaining(self) -> int:
        self._roll()
        return max(0, self._limit - self._used)