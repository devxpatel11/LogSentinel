"""FastAPI application factory (B0, wired up in Week 2).

``uvicorn app.main:app`` imports this module; settings are read once here, so a missing required
setting stops the process at startup with a readable message.

Middleware order (outermost first): RequestContext (request ID, access log, last-resort 500)
-> BodySizeLimit (413 before reading a huge body) -> FastAPI routing and exception handlers.
"""

from __future__ import annotations

import redis
from fastapi import FastAPI

from app import __version__
from app.api import auth, health, incidents, ingest, runbooks
from app.core.breaker import Breaker
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.limits import BodySizeLimitMiddleware
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.ratelimit import RateLimiter
from app.web import routes as web
from app.workers.queue import BatchQueue, make_queue_connection


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="LogSentinel",
        version=__version__,
        description=(
            "Self-hosted log anomaly detection and incident analysis. "
            "All /v1 endpoints need an `X-API-Key` header. Errors always have the shape "
            '`{"error": {"code", "message", "request_id"}}`.'
        ),
    )
    app.state.settings = settings

    # Short timeouts: if Redis is down the limiter decides quickly (fail open/closed).
    redis_client = redis.Redis.from_url(
        settings.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5
    )
    # P1: one breaker for both Redis users. With Redis unreachable a call can take ~4 s (DNS);
    # after one failure both skip Redis for 5 s instead of every request paying again.
    redis_breaker = Breaker(cooldown=5.0)
    app.state.rate_limiter = RateLimiter(
        redis_client,
        settings.rate_limit_per_minute,
        settings.rate_limit_fail_open,
        breaker=redis_breaker,
    )
    # E0: accepted batches are handed to the worker through an RQ queue (best-effort enqueue;
    # the worker's sweeper catches anything that could not be enqueued).
    app.state.batch_queue = BatchQueue(
        make_queue_connection(settings, timeout=0.5), settings, breaker=redis_breaker
    )

    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(ingest.router)
    app.include_router(runbooks.router)
    app.include_router(incidents.router)
    web.install(app)  # O1: /ui pages (server-rendered, no JavaScript)

    # add_middleware puts each new middleware OUTSIDE the previous ones.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()
