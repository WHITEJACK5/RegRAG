"""Contracts for the D19 process-local guards."""
from datetime import date

import pytest

from regrag.serve.limits import (
    CircuitBreaker,
    DailyBudget,
    SlidingWindowLimiter,
    TtlCache,
)


def test_limiter_allows_the_limit_then_reports_retry_after():
    now = [0.0]
    limiter = SlidingWindowLimiter(2, 60.0, clock=lambda: now[0])

    assert limiter.check("ip") == (True, 0.0)
    now[0] = 10.0
    assert limiter.check("ip") == (True, 0.0)

    now[0] = 20.0
    allowed, retry_after = limiter.check("ip")
    assert allowed is False
    assert retry_after == pytest.approx(40.0)

    now[0] = 60.0
    assert limiter.check("ip")[0] is True


def test_limiter_keys_are_independent():
    limiter = SlidingWindowLimiter(1, 10.0, clock=lambda: 0.0)
    assert limiter.check("a")[0] is True
    assert limiter.check("b")[0] is True
    assert limiter.check("a")[0] is False


def test_limiter_rejects_bad_configuration():
    with pytest.raises(ValueError):
        SlidingWindowLimiter(0, 60.0)
    with pytest.raises(ValueError):
        SlidingWindowLimiter(1, 0.0)


def test_breaker_opens_after_threshold_and_probes_once():
    now = [0.0]
    breaker = CircuitBreaker(2, 30.0, clock=lambda: now[0])

    breaker.record_failure()
    assert breaker.state == "closed"
    assert breaker.allow() is True

    breaker.record_failure()
    assert breaker.state == "open"
    assert breaker.allow() is False
    assert breaker.retry_after() == pytest.approx(30.0)

    now[0] = 30.0
    assert breaker.state == "half-open"
    assert breaker.allow() is True
    assert breaker.allow() is False

    breaker.record_success()
    assert breaker.state == "closed"
    assert breaker.allow() is True


def test_failed_half_open_probe_reopens_the_circuit():
    now = [0.0]
    breaker = CircuitBreaker(1, 30.0, clock=lambda: now[0])
    breaker.record_failure()
    assert breaker.state == "open"

    now[0] = 31.0
    assert breaker.allow() is True
    breaker.record_failure()
    assert breaker.state == "open"
    assert breaker.retry_after() == pytest.approx(30.0)

    now[0] = 62.0
    assert breaker.allow() is True


def test_cache_expires_at_the_ttl_boundary():
    now = [0.0]
    cache = TtlCache(max_entries=2, ttl_seconds=10.0, clock=lambda: now[0])
    cache.set("a", 1)
    assert cache.get("a") == 1
    now[0] = 10.0
    assert cache.get("a") is None


def test_cache_evicts_the_least_recently_used():
    cache = TtlCache(max_entries=2, ttl_seconds=100.0, clock=lambda: 0.0)
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("a") == 1
    cache.set("c", 3)
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3


def test_daily_budget_resets_on_the_next_day():
    today = [date(2026, 12, 4)]
    budget = DailyBudget(2, today=lambda: today[0])
    assert budget.remaining == 2
    assert budget.consume() is True
    assert budget.consume() is True
    assert budget.consume() is False
    assert budget.remaining == 0

    today[0] = date(2026, 12, 5)
    assert budget.remaining == 2
    assert budget.consume() is True


def test_budget_rejects_a_non_positive_limit():
    with pytest.raises(ValueError):
        DailyBudget(0)