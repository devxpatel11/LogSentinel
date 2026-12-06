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
