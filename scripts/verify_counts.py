"""Verify the pipeline invariants after a chaos run (E3).

    python scripts/verify_counts.py                  # whole database
    python scripts/verify_counts.py --source chaos-1a2b3c

Checks (exit code 1 if any fails):
  1. every accepted batch has processed_at          (nothing accepted is left unprocessed)
  2. stored events per batch == accepted count       (nothing accepted is lost)
  3. no duplicate (source_id, idempotency_key)       (nothing is stored twice)
  4. every event of a processed batch has a template (processing really happened)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

FILTER = "WHERE (CAST(:source AS text) IS NULL OR s.name = :source)"


def verify(db: Session, source: str | None = None) -> dict:
    p = {"source": source}
    batches, accepted, unprocessed = db.execute(
        text(
            "SELECT count(*), coalesce(sum(b.accepted), 0), "
            "count(*) FILTER (WHERE b.processed_at IS NULL) "
            f"FROM ingest_batches b JOIN sources s ON s.id = b.source_id {FILTER}"
        ),
        p,
    ).one()
    stored = db.execute(
        text(
            "SELECT count(*) FROM log_events e JOIN sources s ON s.id = e.source_id "
            f"{FILTER} AND e.batch_id IS NOT NULL"
        ),
        p,
    ).scalar_one()
    mismatched = db.execute(
        text(
            "SELECT count(*) FROM ingest_batches b JOIN sources s ON s.id = b.source_id "
            f"{FILTER} AND b.accepted <> "
            "(SELECT count(*) FROM log_events e WHERE e.batch_id = b.id)"
        ),
        p,
    ).scalar_one()
    duplicates = db.execute(
        text(
            "SELECT count(*) FROM (SELECT e.source_id, e.idempotency_key FROM log_events e "
            f"JOIN sources s ON s.id = e.source_id {FILTER} "
            "GROUP BY 1, 2 HAVING count(*) > 1) d"
        ),
        p,
    ).scalar_one()
    untemplated = db.execute(
        text(
            "SELECT count(*) FROM log_events e JOIN ingest_batches b ON b.id = e.batch_id "
            f"JOIN sources s ON s.id = e.source_id {FILTER} "
            "AND b.processed_at IS NOT NULL AND e.template_id IS NULL"
        ),
        p,
    ).scalar_one()
    result = {
        "batches": batches,
        "accepted_events": int(accepted),
        "stored_events": stored,
        "unprocessed_batches": unprocessed,
        "batches_with_count_mismatch": mismatched,
        "duplicate_keys": duplicates,
        "processed_events_without_template": untemplated,
    }
    result["ok"] = (
        unprocessed == 0
        and mismatched == 0
        and duplicates == 0
        and untemplated == 0
        and stored == int(accepted)
    )
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--source", help="only batches of this source name")
    args = ap.parse_args(argv)
    from app.db.session import get_sessionmaker

    with get_sessionmaker()() as db:
        result = verify(db, args.source)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
