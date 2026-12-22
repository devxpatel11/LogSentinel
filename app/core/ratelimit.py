"""Fixed-window rate limiter backed by Redis (C3).

Key ``rl:{api_key_id}:{epoch_minute}`` counts requests in the current minute.

Crash safety: ``SET key 0 EX 120 NX`` creates the counter *with* its expiry in one atomic command,
then ``INCR`` bumps it (INCR keeps an existing TTL). If the process dies between the two, the key
still expires, so no counter can live forever (the classic INCR-then-EXPIRE race). Both commands
go in one MULTI/EXEC pipeline, which also saves a round trip.

Burst problem of fixed windows: a client can send ``limit`` requests at 12:00:59 and ``limit``
more at 12:01:00, i.e. 2x the limit within two seconds, because the counter resets at the edge.
A sliding-window log or token bucket smooths that at the cost of more Redis work; for protecting
an ingest endpoint from one runaway client, the fixed window is good enough and easy to reason
about.

Sync redis-py is used because the endpoints are sync ``def`` functions (FastAPI runs them in a
thread pool) and the database layer is sync too; one model of concurrency is simpler to explain.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import redis

from app.core.breaker import Breaker

log = logging.getLogger("logsentinel.ratelimit")

WINDOW_SECONDS = 60
KEY_TTL_SECONDS = 2 * WINDOW_SECONDS  # outlives its window, then disappears


@dataclass(frozen=True)
class Decision:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int  # seconds until the current window ends
    degraded: bool = False  # True when Redis was unreachable and we failed open


class RateLimiterUnavailable(RuntimeError):
    """Redis is down and the limiter is configured to fail closed."""


class RateLimiter:
    def __init__(
        self,
        client: redis.Redis,
        limit: int,
        fail_open: bool,
        clock: Callable[[], float] = time.time,
        breaker: Breaker | None = None,
    ) -> None:
        self.client = client
        self.limit = limit
        self.fail_open = fail_open
        self.clock = clock
        self.breaker = breaker  # P1: skip Redis for a few seconds after it failed

    def hit(self, identity: str | int) -> Decision:
        now = self.clock()
        window = int(now // WINDOW_SECONDS)
        retry_after = max(1, math.ceil((window + 1) * WINDOW_SECONDS - now))
        key = f"rl:{identity}:{window}"
        try:
            if self.breaker is not None and not self.breaker.allow():
                raise redis.ConnectionError("skipped: redis failed moments ago (breaker open)")
            pipe = self.client.pipeline(transaction=True)
            pipe.set(key, 0, ex=KEY_TTL_SECONDS, nx=True)
            pipe.incr(key)
            _, count = pipe.execute()
        except redis.RedisError as exc:
            if self.breaker is not None and self.breaker.allow():
                self.breaker.failure()  # a real failure (not a skip): open the breaker
            if self.fail_open:
                log.warning("rate limiter degraded: redis unavailable (%s)", type(exc).__name__)
                return Decision(True, self.limit, self.limit, retry_after, degraded=True)
            raise RateLimiterUnavailable from exc
        if self.breaker is not None:
            self.breaker.success()
        count = int(count)
        return Decision(
            allowed=count <= self.limit,
            limit=self.limit,
            remaining=max(0, self.limit - count),
            retry_after=retry_after,
        )
