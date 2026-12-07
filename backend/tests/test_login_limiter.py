import pytest
from fastapi import HTTPException

from minilog.api.auth import LoginAttemptLimiter


def test_expiry_reclaims_stale_entries_across_dimensions() -> None:
    clock = [1_000]
    limiter = LoginAttemptLimiter(capacity_per_dimension=2, clock=lambda: clock[0])
    settings = (3, 100)
    source_a = ("source", "a")
    user_a = ("username", "a")
    source_b = ("source", "b")
    user_b = ("username", "b")

    limiter.enforce((source_a, user_a), *settings)
    limiter.record_failure((source_a, user_a))
    limiter.enforce((source_b, user_b), *settings)
    limiter.record_failure((source_b, user_b))

    clock[0] = 101_001
    source_c = ("source", "c")
    user_c = ("username", "c")
    limiter.enforce((source_c, user_c), *settings)

    assert source_c in limiter.attempts
    assert user_c in limiter.attempts
    assert source_a not in limiter.attempts
    assert user_a not in limiter.attempts
    assert len(limiter.attempts) == 2


def test_capacity_preserves_live_counters_and_fails_closed_for_new_keys() -> None:
    clock = [1_000]
    limiter = LoginAttemptLimiter(capacity_per_dimension=1, clock=lambda: clock[0])
    source_a = ("source", "a")
    user_a = ("username", "a")
    limiter.enforce((source_a, user_a), limit=2, window_seconds=100)
    limiter.record_failure((source_a, user_a))
    source_b = ("source", "b")
    user_b = ("username", "b")

    with pytest.raises(HTTPException) as limited:
        limiter.enforce((source_b, user_b), limit=2, window_seconds=100)

    assert limited.value.status_code == 429
    assert list(limiter.attempts[source_a]) == [1_000]
    assert list(limiter.attempts[user_a]) == [1_000]
    assert source_b not in limiter.attempts
    assert user_b not in limiter.attempts


def test_expired_capacity_recovers_without_clearing_live_other_dimension() -> None:
    clock = [1_000]
    limiter = LoginAttemptLimiter(capacity_per_dimension=1, clock=lambda: clock[0])
    source_a = ("source", "a")
    user_a = ("username", "a")
    limiter.enforce((source_a, user_a), limit=2, window_seconds=100)
    limiter.record_failure((source_a, user_a))
    clock[0] = 101_001

    source_b = ("source", "b")
    user_b = ("username", "b")
    limiter.enforce((source_b, user_b), limit=2, window_seconds=100)

    assert source_a not in limiter.attempts
    assert user_a not in limiter.attempts
    assert source_b in limiter.attempts
    assert user_b in limiter.attempts


def test_capacity_is_isolated_between_dimensions() -> None:
    clock = [1_000]
    limiter = LoginAttemptLimiter(capacity_per_dimension=2, clock=lambda: clock[0])
    source_a = ("source", "a")
    user_a = ("username", "a")
    user_b = ("username", "b")
    limiter.enforce((source_a, user_a), limit=2, window_seconds=100)
    limiter.record_failure((source_a, user_a))
    limiter.enforce((user_b,), limit=2, window_seconds=100)

    # Username capacity is full; the source dimension still has its own free slot.
    with pytest.raises(HTTPException):
        limiter.enforce((("source", "b"), ("username", "c")), limit=2, window_seconds=100)
    limiter.enforce((("source", "b"),), limit=2, window_seconds=100)

    assert list(limiter.attempts[source_a]) == [1_000]
    assert list(limiter.attempts[user_a]) == [1_000]
    assert ("source", "b") in limiter.attempts
    assert ("username", "c") not in limiter.attempts


def test_attempt_at_exact_cutoff_remains_counted_until_older_than_window() -> None:
    clock = [1_000]
    limiter = LoginAttemptLimiter(clock=lambda: clock[0])
    key = ("username", "alice")
    limiter.enforce((key,), limit=1, window_seconds=1)
    limiter.record_failure((key,))

    clock[0] = 2_000
    with pytest.raises(HTTPException):
        limiter.enforce((key,), limit=1, window_seconds=1)

    clock[0] = 2_001
    limiter.enforce((key,), limit=1, window_seconds=1)
    assert key in limiter.attempts
    assert not limiter.attempts[key]


def test_success_clears_only_the_username_counter() -> None:
    clock = [1_000]
    limiter = LoginAttemptLimiter(clock=lambda: clock[0])
    source = ("source", "a")
    username = ("username", "alice")
    limiter.enforce((source, username), limit=3, window_seconds=100)
    limiter.record_failure((source, username))

    limiter.clear_username(username)

    assert list(limiter.attempts[source]) == [1_000]
    assert username not in limiter.attempts
