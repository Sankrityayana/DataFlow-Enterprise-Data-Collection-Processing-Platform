from app.core.ratelimit import RateLimiter


def test_attempts_under_the_limit_are_allowed():
    limiter = RateLimiter(limit=3, window_seconds=60)
    assert all(limiter.allow("k") for _ in range(3))


def test_the_attempt_after_the_limit_is_blocked():
    limiter = RateLimiter(limit=3, window_seconds=60)
    for _ in range(3):
        limiter.allow("k")
    assert not limiter.allow("k")


def test_keys_are_independent():
    limiter = RateLimiter(limit=1, window_seconds=60)
    assert limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")


def test_old_attempts_fall_out_of_the_window():
    limiter = RateLimiter(limit=1, window_seconds=0)
    assert limiter.allow("k")
    assert limiter.allow("k")


def test_reset_clears_one_key_or_all():
    limiter = RateLimiter(limit=1, window_seconds=60)
    limiter.allow("a")
    limiter.allow("b")
    limiter.reset("a")
    assert limiter.allow("a")
    limiter.reset()
    assert limiter.allow("b")
