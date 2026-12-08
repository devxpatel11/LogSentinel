"""Empty the ingested data of the DEV database (I3 preparation).

    python scripts/reset_dev_data.py --yes

Why: before I2 the worker mined templates from whole raw lines (header included); since I2 it
parses the message only, exactly like the offline pipeline. Events parsed the old way would mix
two template vocabularies, so the end-to-end run starts from empty ingest tables.

Deletes: anomaly_scores, session_events, log_events, ingest_batches, templates, parser_state.
Keeps:   api_keys, sources, model_versions, alembic_version.
Refuses unless API_ENV=dev. Back up first:
    docker compose exec -T db pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc > <backup>.dump
Restart the worker afterwards (it caches the parser state in memory).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402

TABLES = "anomaly_scores, session_events, log_events, ingest_batches, templates, parser_state"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="really delete")
    args = ap.parse_args(argv)
    settings = get_settings()
    if settings.api_env != "dev":
        print(f"refusing: API_ENV={settings.api_env!r}, this script only runs against dev")
        return 2
    if not args.yes:
        print(f"would empty: {TABLES} (pass --yes)")
        return 1
    from app.db.session import get_sessionmaker

    with get_sessionmaker()() as db:
        before = db.execute(text("select count(*) from log_events")).scalar_one()
        db.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY"))
        db.commit()
    print(f"emptied {TABLES} ({before:,} log events removed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
