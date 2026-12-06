"""Sweeper (E0/E3): re-enqueue accepted batches that are still unprocessed.

Covers every way a job can disappear between "accepted" and "processed": Redis was down when the
API tried to enqueue, Redis lost its data on a restart, or a job expired. The database, not the
queue, is the source of truth: ``ingest_batches.processed_at IS NULL`` means "work still owed".

Poison batches (``attempts >= job_max_attempts``) are NOT requeued forever; they are reported and
left for a human (``scripts/requeue_failed.py --poison``).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import IngestBatch
from app.workers.queue import BatchQueue

log = logging.getLogger(__name__)


def unprocessed_batches(
    db: Session, settings: Settings, now: datetime | None = None, limit: int = 1000
) -> list[tuple[str, int]]:
    cutoff = (now or datetime.now(UTC)) - timedelta(seconds=settings.sweep_min_age_seconds)
    rows = db.execute(
        select(IngestBatch.id, IngestBatch.attempts)
        .where(IngestBatch.processed_at.is_(None), IngestBatch.created_at < cutoff)
        .order_by(IngestBatch.created_at)
        .limit(limit)
    ).all()
    return [(str(bid), attempts) for bid, attempts in rows]


def sweep(
    sessions: sessionmaker[Session],
    queue: BatchQueue,
    settings: Settings,
    now: datetime | None = None,
) -> dict:
    """One pass. Returns counts so the caller (and tests) can see what happened."""
    with sessions() as db:
        pending = unprocessed_batches(db, settings, now)
    requeued = live = poison = failed = 0
    for batch_id, attempts in pending:
        if attempts >= settings.job_max_attempts:
            poison += 1
            continue
        if queue.is_live(batch_id, now):
            live += 1
            continue
        if queue.enqueue(batch_id, now):
            requeued += 1
        else:
            failed += 1
    result = {
        "pending": len(pending),
        "requeued": requeued,
        "live": live,
        "poison": poison,
        "enqueue_failed": failed,
    }
    if requeued or poison or failed:
        log.warning("sweep found unprocessed batches", extra={"fields": result})
    return result
