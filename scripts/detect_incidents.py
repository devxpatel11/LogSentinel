"""Run one live incident-detection pass now (Week 15; normally the analysis worker does this).

    python scripts/detect_incidents.py [--no-enqueue] [--quiet-seconds 120]

Flagged, settled sessions that are in no incident yet become incidents (app/incidents/live.py);
each new incident's analysis job is enqueued unless --no-enqueue (then the analysis worker's
sweeper enqueues pending incidents after 2 minutes). Uses the host .env (127.0.0.1 URLs).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.db.session import get_sessionmaker  # noqa: E402
from app.incidents.live import detect_incidents  # noqa: E402
from app.orchestrator.jobs import enqueue_analysis  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--no-enqueue", action="store_true")
    ap.add_argument("--quiet-seconds", type=int, default=s.incident_quiet_seconds)
    args = ap.parse_args(argv)
    res = detect_incidents(
        get_sessionmaker(),
        quiet_s=args.quiet_seconds,
        gap_s=s.incident_gap_seconds,
        max_new=s.incident_max_new_per_pass,
        max_pending=s.incident_max_pending,
        max_pending_per_source=s.incident_max_pending_per_source,
        enqueue=None if args.no_enqueue or not s.analysis_enabled else enqueue_analysis,
    )
    print(json.dumps(res.__dict__, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
