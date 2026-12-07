"""Worker task ``score_sessions(batch_id)`` (I2): score every session a batch touched.

Runs after ``process_batch`` (enqueued as its own RQ job ``score-<batch id>``, so a scoring failure
is retried on its own and never undoes parsing). For each session key that has an event in the
batch, ALL events of that session stored so far are scored again with every ACTIVE model version
in ``SERVED_MODELS``, and one ``anomaly_scores`` row per (session, model version) is upserted.

* Idempotent: re-running gives the same rows (scores are deterministic; the upsert replaces).
* A session grows over time (HDFS blocks get events hours apart), so a decision is provisional
  until the session stops receiving events. The upsert never replaces a score computed from MORE
  events with one computed from fewer (a late, slower job cannot overwrite a newer score).
* Version switch: the active row is read on every job; the cache reloads only when it changes.
"""

from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import AnomalyScore, LogEvent, SessionEvent
from app.ml.registry import active_versions

log = logging.getLogger(__name__)

_cache = None  # ModelCache, created on first use (imports numpy/sklearn/torch lazily)


def model_cache(model_dir: str | Path | None = None):  # type: ignore[no-untyped-def]
    global _cache
    from app.ml.serving import ModelCache

    directory = Path(model_dir or get_settings().model_dir)
    if _cache is None or _cache.model_dir != directory:
        _cache = ModelCache(directory)
    return _cache


def reset_model_cache() -> None:
    global _cache
    _cache = None


def preload_models(
    sessions: sessionmaker[Session] | None = None, model_dir: str | Path | None = None
) -> list[str]:
    """Load the active versions into this process's cache (I3 fix).

    RQ's ``Worker`` forks a work horse per job, and a forked child's cache dies with it: measured
    in I3, every scoring job re-imported torch/scikit-learn and reloaded both models (~2.6 s of a
    ~2.9 s job). Loading them in the PARENT before the fork lets every child inherit them
    (copy-on-write). Only loads weights; no forward pass in the parent, so torch's thread pool is
    first started inside a child. Called at worker start and on every sweep, so a newly activated
    version reaches the parent too; a child still checks the active row and reloads if it differs.
    """
    if sessions is None:
        from app.db.session import get_sessionmaker

        sessions = get_sessionmaker()
    with sessions() as db:
        versions = active_versions(db, get_settings().served_models)
    cache = model_cache(model_dir)
    return [f"{cache.get(row).name} v{row.version}" for row in versions]


def session_lines(db: Session, keys: list[str]) -> dict[str, list[str]]:
    """All stored raw lines of each session, in arrival order (= log order for one shipper)."""
    out: dict[str, list[str]] = {k: [] for k in keys}
    rows = db.execute(
        select(SessionEvent.session_key, LogEvent.raw_line)
        .join(LogEvent, LogEvent.id == SessionEvent.event_id)
        .where(SessionEvent.session_key.in_(keys))
        .order_by(SessionEvent.session_key, LogEvent.id)
    )
    for key, line in rows:
        out[key].append(line)
    return out


def score_sessions(
    batch_id: str | uuid.UUID,
    sessions: sessionmaker[Session] | None = None,
    model_dir: str | Path | None = None,
) -> dict:
    if sessions is None:
        from app.db.session import get_sessionmaker

        sessions = get_sessionmaker()
    settings = get_settings()
    bid = uuid.UUID(str(batch_id))
    started = time.perf_counter()
    with sessions() as db:
        versions = active_versions(db, settings.served_models)
        if not versions:
            return {"batch_id": str(bid), "status": "no_active_model"}
        keys = list(
            db.scalars(
                select(SessionEvent.session_key)
                .join(LogEvent, LogEvent.id == SessionEvent.event_id)
                .where(LogEvent.batch_id == bid)
                .distinct()
                .order_by(SessionEvent.session_key)
            )
        )
        if not keys:
            return {"batch_id": str(bid), "status": "no_sessions"}
        lines = session_lines(db, keys)
        cache = model_cache(model_dir)
        written = 0
        stages = {"fetch": time.perf_counter() - started, "write": 0.0}
        for row in versions:
            t0 = time.perf_counter()
            model = cache.get(row)
            scores = model.score([lines[k] for k in keys])
            flags = model.decide(scores)
            t1 = time.perf_counter()
            stages[f"score_{row.name}"] = t1 - t0
            values = [
                {
                    "session_key": k,
                    "model_version_id": row.id,
                    "score": float(s),
                    "decision": bool(f),
                    "n_events": len(lines[k]),
                    "batch_id": bid,
                }
                for k, s, f in zip(keys, scores, flags, strict=True)
            ]
            stmt = pg_insert(AnomalyScore).values(values)
            stmt = stmt.on_conflict_do_update(
                constraint="uq_anomaly_scores_session_version",
                set_={
                    "score": stmt.excluded.score,
                    "decision": stmt.excluded.decision,
                    "n_events": stmt.excluded.n_events,
                    "batch_id": stmt.excluded.batch_id,
                    "scored_at": func.now(),
                },
                where=AnomalyScore.n_events <= stmt.excluded.n_events,
            )
            db.execute(stmt)
            written += len(values)
            stages["write"] += time.perf_counter() - t1
        t2 = time.perf_counter()
        db.commit()
        stages["write"] += time.perf_counter() - t2
    result = {
        "batch_id": str(bid),
        "status": "scored",
        "sessions": len(keys),
        "rows": written,
        "models": {r.name: r.version for r in versions},
        "events": sum(len(v) for v in lines.values()),
        "ms": round((time.perf_counter() - started) * 1000, 1),
        "stages_ms": {k: round(v * 1000, 1) for k, v in stages.items()},
    }
    log.info("sessions scored", extra={"fields": result})
    return result
