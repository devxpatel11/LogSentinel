"""Consumer side (E0): ``process_batch(batch_id)``, run by the RQ worker.

Delivery is at-least-once: a job can run twice (worker killed after the commit but before RQ marked
the job finished, a retry, or a sweeper requeue). The job is therefore idempotent:

* a batch with ``processed_at`` set is skipped immediately;
* the job never inserts event rows, it only fills ``template_id`` on rows the API already stored,
  so re-running cannot duplicate anything;
* ``template_id`` and ``processed_at`` are written in ONE transaction, so a crash leaves either
  "not processed" (the next run repeats the work) or "fully processed", never a half state.

The parser sees the MESSAGE of each line, with the log header (date, time, thread, level,
component) stripped exactly as in the offline pipeline (``app/ml/logformat.py``); the same
transaction records which session (HDFS block) each event belongs to (``session_events``). After the
commit a separate job, ``score_sessions(batch_id)``, scores the touched sessions (I2).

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
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import IngestBatch, LogEvent, ParserState, SessionEvent
from app.db.template_store import PostgresTemplateStore
from app.ml.logformat import split_line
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
        # Stage timers (I3, docs/PERFORMANCE.md): sessionise = header split + session keys + the
        # session_events insert; parse = template mining + parser checkpoint; write = template ids.
        t0 = time.perf_counter()
        msgs = [split_line(line) for _, line in rows]
        t1 = time.perf_counter()
        updates = [
            {"eid": eid, "tid": parser.parse(m.content).template_id}
            for (eid, _), m in zip(rows, msgs, strict=True)
        ]
        members = [
            {"session_key": k, "event_id": eid}
            for (eid, _), m in zip(rows, msgs, strict=True)
            for k in m.session_keys
        ]
        parser.checkpoint()  # snapshot first: every committed template_id is in a saved state
        _cache[name] = (_state_version(db, name), parser)
        t2 = time.perf_counter()

        if updates:
            db.connection().execute(
                update(LogEvent.__table__)
                .where(LogEvent.__table__.c.id == bindparam("eid"))
                .values(template_id=bindparam("tid")),
                updates,
            )
        t3 = time.perf_counter()
        if members:
            db.execute(pg_insert(SessionEvent).values(members).on_conflict_do_nothing())
        t4 = time.perf_counter()
        db.execute(update(IngestBatch).where(IngestBatch.id == bid).values(processed_at=func.now()))
        db.commit()  # releases the advisory lock (transaction-level)

    if get_settings().scoring_enabled:
        _enqueue_scoring(bid)
    result = {
        "batch_id": str(bid),
        "status": "processed",
        "events": len(updates),
        "session_links": len(members),
        "attempt": attempts,
        "ms": round((time.perf_counter() - started) * 1000, 1),
        "stages_ms": {
            "sessionise": round((t1 - t0 + t4 - t3) * 1000, 1),
            "parse": round((t2 - t1) * 1000, 1),
            "write": round((t3 - t2) * 1000, 1),
        },
    }
    log.info("batch processed", extra={"fields": result})
    return result


def _enqueue_scoring(bid: uuid.UUID) -> None:
    """Queue ``score_sessions`` as its own job (own retries). Outside RQ (tests, scripts) the caller
    runs ``score_sessions`` itself. Failure to enqueue is logged, never raised: parsing is done."""
    from rq import Queue, Retry, get_current_job

    job = get_current_job()
    if job is None:
        return
    try:
        Queue(job.origin, connection=job.connection).enqueue_call(
            "app.workers.scoring.score_sessions",
            args=(str(bid),),
            job_id=f"score-{bid}",
            timeout=get_settings().job_timeout_seconds,
            retry=Retry(max=2, interval=[5, 30]),
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )
    except Exception as exc:  # Redis hiccup: scores can be rebuilt with scripts/rescore.py
        log.warning(
            "could not enqueue scoring",
            extra={"fields": {"batch_id": str(bid), "error": type(exc).__name__}},
        )
