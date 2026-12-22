"""A minimal circuit breaker for the API's Redis calls (P1, Week 15).

Why: with the Redis container stopped, every Redis call in the API first waits for a DNS lookup
that fails after ~3.9 s (Docker's resolver forwards the unknown name upstream), and one ingest
request makes up to three calls (rate limiter, job lookup, enqueue): 11.6 s per request, longer
than a typical client timeout, although Redis is optional for ingest (the limiter fails open and
the sweeper enqueues what could not be enqueued). Measured in the P1 "Redis down" scenario.

How: after a failure the breaker is "open" for ``cooldown`` seconds and callers skip Redis
(same outcome as a failed call, without the wait). The first call after the cooldown tries Redis
again; success closes the breaker, failure opens it for another cooldown. So during an outage at
most one request per cooldown pays the timeout. Thread-safe enough for this use: the worst case
of a race is one extra Redis attempt.
"""

from __future__ import annotations

import time
from collections.abc import Callable


class Breaker:
    def __init__(self, cooldown: float = 5.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.cooldown = cooldown
        self.clock = clock
        self._open_until = 0.0

    def allow(self) -> bool:
        """False while open: skip the call and take the failure path straight away."""
        return self.clock() >= self._open_until

    def failure(self) -> None:
        self._open_until = self.clock() + self.cooldown

    def success(self) -> None:
        self._open_until = 0.0
