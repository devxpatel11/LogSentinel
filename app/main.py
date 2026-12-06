"""FastAPI application factory (B0).

``uvicorn app.main:app`` imports this module; settings are read once here, so a missing required
setting stops the process at startup with a readable message.
"""

from __future__ import annotations

from fastapi import FastAPI

from app import __version__
from app.api import health
from app.core.config import Settings, get_settings
from app.core.logging import RequestContextMiddleware, configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="LogSentinel",
        version=__version__,
        description="Self-hosted log anomaly detection and incident analysis.",
    )
    app.state.settings = settings
    app.include_router(health.router)

    # Added last = outermost: it sees every request and every unhandled error.
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()
