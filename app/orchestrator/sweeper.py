"""Re-enqueue incidents whose analysis job was lost (M2): 'pending' rows older than 2 minutes and
'analysing' rows whose worker died (stale). The claim in ``analyse_incident`` makes a duplicate
job harmless, so the sweeper may enqueue generously."""

from __future__ import annotations

import logging
import threading
from typing import Any

from sqlalchemy import text

from app.orchestrator.jobs import STALE_S, enqueue_analysis

log = logging.getLogger(__name__)


def lost_incidents(sessions: Any, pending_age_s: int = 120, stale_s: int = STALE_S) -> list[str]:
    with sessions() as db:
        return list(
            db.scalars(
                text(
                    "SELECT id FROM incidents WHERE (status = 'pending' AND updated_at < now() - "
                    "make_interval(secs => :p)) OR (status = 'analysing' AND updated_at < now() - "
                    "make_interval(secs => :s)) ORDER BY created_at LIMIT 100"
                ),
                {"p": pending_age_s, "s": stale_s},
            )
        )


def sweep_incidents_forever(connection: Any, stop: threading.Event, interval: int = 60) -> None:
    from app.db.session import get_sessionmaker

    while not stop.wait(interval):
        try:
            for inc in lost_incidents(get_sessionmaker()):
                enqueue_analysis(inc, connection=connection)
        except Exception as exc:
            log.warning("incident sweep failed", extra={"fields": {"error": type(exc).__name__}})
