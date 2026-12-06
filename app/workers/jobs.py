"""Consumer side (E0): ``process_batch(batch_id)``, run by the RQ worker.

Delivery is at-least-once: a job can run twice (worker killed after the commit but before RQ marked
the job finished, a retry, or a sweeper requeue). The job is therefore idempotent:

* a batch with ``processed_at`` set is skipped immediately;
* the job never inserts event rows, it only fills ``template_id`` on rows the API already stored,
  so re-running cannot duplicate anything;
* ``template_id`` and ``processed_at`` are written in ONE transaction, so a crash leaves either
  "not processed" (the next run repeats the work) or "fully processed", never a half state.

Parsing is stateful (the Drain tree lives in the worker's memory and in ``parser_state``). Two
workers parsing at the same time could each create "cluster 17" for different templates, so the
parse-and-commit section holds a Postgres advisory lock, and a worker reloads the parser when
another worker has checkpointed since this worker last did (``parser_state.updated_at``).
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime

from sqlalchemy import bindparam, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import IngestBatch, LogEvent, ParserState
from app.db.template_store import PostgresTemplateStore
from app.ml.parser import LogParser, get_parser

log = logging.getLogger(__name__)

PARSER_LOCK_KEY = 0x4C53_5052  # "LSPR": constant key for pg_advisory_xact_lock

# Per-process parser cache: (parser name, parser_state.updated_at we last saw or wrote, parser).
_cache: dict[str, tuple[datetime | None, LogParser]] = {}


def _state_version(db: Session, name: str) -> datetime | None:
    return db.scalar(select(ParserState.updated_at).where(ParserState.parser == name))


def _parser_for(db: Session, sessions: sessionmaker[Session], name: str) -> LogParser:
    """The cached parser, rebuilt from Postgres if another process checkpointed in between."""
    current = _state_version(db, name)
    cached = _cache.get(name)
    if cached is None or cached[0] != current:
        _cache[name] = (current, get_parser(name, PostgresTemplateStore(sessions)))
    return _cache[name][1]


def reset_parser_cache() -> None:
    _cache.clear()


def process_batch(
    batch_id: str | uuid.UUID,
    sessions: sessionmaker[Session] | None = None,
    parser_name: str | None = None,
) -> dict:
    """Assign a template to every event of the batch and mark the batch processed."""
    if sessions is None:
        from app.db.session import get_sessionmaker

        sessions = get_sessionmaker()
    name = parser_name or get_settings().parser
    bid = uuid.UUID(str(batch_id))
    started = time.perf_counter()

    # Count the attempt in its own short transaction, so it survives a crash of the work below.
    with sessions() as db:
        attempts = db.execute(
            update(IngestBatch)
            .where(IngestBatch.id == bid, IngestBatch.processed_at.is_(None))
            .values(attempts=IngestBatch.attempts + 1)
            .returning(IngestBatch.attempts)
        ).scalar()
        db.commit()
    if attempts is None:
        with sessions() as db:
            exists = db.scalar(select(func.count()).where(IngestBatch.id == bid))
        status = "already_processed" if exists else "missing"
        return {"batch_id": str(bid), "status": status}

    with sessions() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": PARSER_LOCK_KEY})
        # Re-check under the lock: a concurrent run may have finished the batch meanwhile.
        done = db.scalar(select(IngestBatch.processed_at).where(IngestBatch.id == bid))
        if done is not None:
            return {"batch_id": str(bid), "status": "already_processed"}

        parser = _parser_for(db, sessions, name)
        rows = db.execute(
            select(LogEvent.id, LogEvent.raw_line)
            .where(LogEvent.batch_id == bid)
            .order_by(LogEvent.id)
        ).all()
        updates = [{"eid": eid, "tid": parser.parse(line).template_id} for eid, line in rows]
        parser.checkpoint()  # snapshot first: every committed template_id is in a saved state
        _cache[name] = (_state_version(db, name), parser)

        if updates:
            db.connection().execute(
                update(LogEvent.__table__)
                .where(LogEvent.__table__.c.id == bindparam("eid"))
                .values(template_id=bindparam("tid")),
                updates,
            )
        db.execute(update(IngestBatch).where(IngestBatch.id == bid).values(processed_at=func.now()))
        db.commit()  # releases the advisory lock (transaction-level)

    result = {
        "batch_id": str(bid),
        "status": "processed",
        "events": len(updates),
        "attempt": attempts,
        "ms": round((time.perf_counter() - started) * 1000, 1),
    }
    log.info("batch processed", extra={"fields": result})
    return result
