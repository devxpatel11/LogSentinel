"""C3: fixed-window rate limiter, unit level (real Redis, controlled clock) and through the API."""

from __future__ import annotations

import redis
from sqlalchemy import Engine

from app.core.ratelimit import KEY_TTL_SECONDS, RateLimiter
from tests.api_fixtures import build_api


class Clock:
    def __init__(self, t: float) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


DEAD_REDIS = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2, socket_timeout=0.2)


def test_limit_plus_one_is_blocked_then_recovers(redis_client: redis.Redis) -> None:
    clock = Clock(1_800_000_010.0)  # 10 s into a minute
    rl = RateLimiter(redis_client, limit=5, fail_open=True, clock=clock)
    decisions = [rl.hit("k1") for _ in range(6)]
    assert [d.allowed for d in decisions] == [True] * 5 + [False]
    assert decisions[-1].retry_after == 50  # seconds left in this window
    clock.t += 50  # next window
    assert rl.hit("k1").allowed


def test_clock_jumps_change_the_limit_by_at_most_one_window(redis_client: redis.Redis) -> None:
    # CRITIC chaos #3 (Week 15): the limiter uses wall-clock windows. A forward jump starts a
    # fresh window (at most one extra window of requests); a backward jump returns to a window
    # whose counter may still exist (at most one window of stricter limiting). Retry-After stays
    # within 1..60 s either way; nothing is stuck.
    clock = Clock(1_800_000_010.0)
    rl = RateLimiter(redis_client, limit=2, fail_open=True, clock=clock)
    assert [rl.hit("jump").allowed for _ in range(3)] == [True, True, False]
    clock.t += 3600  # forward one hour
    assert rl.hit("jump").allowed
    clock.t -= 3600  # back again: the old window's counter is still there (TTL 120 s)
    blocked = rl.hit("jump")
    assert not blocked.allowed and 1 <= blocked.retry_after <= 60
    clock.t += 60  # the next real window
    assert rl.hit("jump").allowed


def test_keys_are_per_identity(redis_client: redis.Redis) -> None:
    rl = RateLimiter(redis_client, limit=1, fail_open=True, clock=Clock(1_800_000_000.0))
    assert rl.hit("a").allowed and rl.hit("b").allowed
    assert not rl.hit("a").allowed


def test_counter_always_has_expiry(redis_client: redis.Redis) -> None:
    clock = Clock(1_800_000_000.0)
    RateLimiter(redis_client, limit=10, fail_open=True, clock=clock).hit("ttl")
    key = f"rl:ttl:{int(clock.t // 60)}"
    ttl = redis_client.ttl(key)
    assert 0 < ttl <= KEY_TTL_SECONDS


def test_redis_down_fail_open_allows() -> None:
    d = RateLimiter(DEAD_REDIS, limit=1, fail_open=True).hit("x")
    assert d.allowed and d.degraded


def test_api_429_with_retry_after(clean_db: Engine, test_db_url: str, redis_client) -> None:
    api = build_api(clean_db, test_db_url, rate_limit_per_minute=3)
    _, key = api.make_key()
    codes = [api.client.get("/v1/whoami", headers={"X-API-Key": key}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    resp = api.client.get("/v1/whoami", headers={"X-API-Key": key})
    assert resp.status_code == 429
    assert 1 <= int(resp.headers["Retry-After"]) <= 60
    assert resp.json()["error"]["code"] == "rate_limited"


def test_api_redis_down_fail_closed_503(clean_db: Engine, test_db_url: str) -> None:
    api = build_api(clean_db, test_db_url, rate_limit_fail_open=False)
    api.app.state.rate_limiter.client = DEAD_REDIS
    _, key = api.make_key()
    resp = api.client.get("/v1/whoami", headers={"X-API-Key": key})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "service_unavailable"
    assert "Traceback" not in resp.text


def test_api_redis_down_fail_open_200(clean_db: Engine, test_db_url: str) -> None:
    api = build_api(clean_db, test_db_url, rate_limit_fail_open=True)
    api.app.state.rate_limiter.client = DEAD_REDIS
    _, key = api.make_key()
    assert api.client.get("/v1/whoami", headers={"X-API-Key": key}).status_code == 200


class CountingDeadRedis:
    """Stands in for an unreachable Redis and counts how often it was actually tried."""

    def __init__(self) -> None:
        self.tries = 0

    def pipeline(self, transaction: bool = True):  # noqa: ANN201
        self.tries += 1
        raise redis.ConnectionError("unreachable")


def test_breaker_opens_for_the_cooldown_then_lets_one_call_through() -> None:
    from app.core.breaker import Breaker

    clock = Clock(100.0)
    b = Breaker(cooldown=5.0, clock=clock)
    assert b.allow()
    b.failure()
    assert not b.allow()
    clock.t = 104.9
    assert not b.allow()
    clock.t = 105.0
    assert b.allow()  # the next call may try Redis again
    b.failure()
    assert not b.allow()
    b.success()
    assert b.allow()


def test_limiter_skips_redis_while_the_breaker_is_open() -> None:
    """P1: after one failed Redis call the limiter fails open at once instead of waiting again."""
    from app.core.breaker import Breaker

    clock = Clock(0.0)
    dead = CountingDeadRedis()
    limiter = RateLimiter(dead, limit=5, fail_open=True, breaker=Breaker(5.0, clock=clock))  # type: ignore[arg-type]
    assert limiter.hit("k").degraded and dead.tries == 1
    for _ in range(10):
        assert limiter.hit("k").allowed
    assert dead.tries == 1  # skipped while open
    clock.t = 6.0
    limiter.hit("k")
    assert dead.tries == 2  # one probe after the cooldown


def test_limiter_closes_the_breaker_when_redis_answers(redis_client: redis.Redis) -> None:
    from app.core.breaker import Breaker

    b = Breaker(5.0)
    b.failure()
    b._open_until = 0.0  # cooldown over
    d = RateLimiter(redis_client, limit=5, fail_open=True, breaker=b).hit("breaker-ok")
    assert not d.degraded and b.allow()


def test_api_ingest_with_redis_down_makes_one_redis_attempt(
    clean_db: Engine, test_db_url: str, monkeypatch
) -> None:
    """The limiter's failure opens the shared breaker, so the enqueue is skipped (no second
    wait) and the batch is still accepted: the sweeper enqueues it when Redis is back."""
    api = build_api(clean_db, test_db_url, rate_limit_fail_open=True)
    dead = CountingDeadRedis()
    api.app.state.rate_limiter.client = dead
    queue = api.app.state.batch_queue

    def must_not_be_called(*a, **k):  # noqa: ANN002, ANN003, ANN202
        raise AssertionError("enqueue reached Redis while the breaker was open")

    monkeypatch.setattr(queue, "is_live", must_not_be_called)
    monkeypatch.setattr(queue.queue, "enqueue_call", must_not_be_called)
    _, key = api.make_key()
    body = {
        "source": "s",
        "idempotency_key": "b1",
        "events": [{"ts": "2026-12-01T10:00:00Z", "line": "x"}],
    }
    resp = api.client.post("/v1/ingest", json=body, headers={"X-API-Key": key})
    assert resp.status_code == 202, resp.text
    assert dead.tries == 1 and api.count("ingest_batches") == 1
