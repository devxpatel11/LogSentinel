"""Rebuild anomaly scores outside the queue (I2 recovery tool).

    python scripts/rescore.py --batch BATCH_ID      # score the sessions one batch touched
    python scripts/rescore.py --missing             # every processed batch with no score rows
                                                    # for the CURRENT active versions
    python scripts/rescore.py --all                 # every processed batch (e.g. after
                                                    # activating a new model version)

When is this needed? ``process_batch`` enqueues ``score_sessions`` after it commits. If Redis is
unreachable at that instant the batch is parsed but never scored (the worker logs "could not
enqueue scoring"). Scoring is idempotent and never replaces a score built from more events, so
running this script twice, or alongside the worker, is safe. It runs the same function the worker
runs, in this process (needs the ML extras and MODEL_DIR).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import exists, select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.models import AnomalyScore, IngestBatch, LogEvent, SessionEvent  # noqa: E402
from app.ml.registry import active_versions  # noqa: E402


def batches_to_score(db, missing_only: bool) -> list:  # type: ignore[no-untyped-def]
    """Processed batches that linked at least one session (oldest first)."""
    has_sessions = exists(
        select(SessionEvent.event_id)
        .join(LogEvent, LogEvent.id == SessionEvent.event_id)
        .where(LogEvent.batch_id == IngestBatch.id)
    )
    q = select(IngestBatch.id).where(IngestBatch.processed_at.is_not(None), has_sessions)
    if missing_only:
        ids = [v.id for v in active_versions(db, get_settings().served_models)]
        scored = exists(
            select(AnomalyScore.id).where(
                AnomalyScore.batch_id == IngestBatch.id, AnomalyScore.model_version_id.in_(ids)
            )
        )
        q = q.where(~scored)
    return list(db.scalars(q.order_by(IngestBatch.created_at)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--batch")
    g.add_argument("--missing", action="store_true")
    g.add_argument("--all", action="store_true")
    args = ap.parse_args(argv)

    from app.db.session import get_sessionmaker
    from app.workers.scoring import score_sessions

    sessions = get_sessionmaker()
    if args.batch:
        todo = [args.batch]
    else:
        with sessions() as db:
            todo = batches_to_score(db, missing_only=args.missing)
    print(f"{len(todo)} batch(es) to score")
    total = 0
    for bid in todo:
        res = score_sessions(bid, sessions=sessions)
        if res["status"] == "no_active_model":
            print("no active model version: register and activate one first")
            return 1
        total += res.get("rows", 0)
    print(f"done: {total} anomaly_scores rows written or confirmed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
