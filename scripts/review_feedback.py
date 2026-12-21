"""Owner review of feedback (O2): list unreviewed rows, or set the reviewed label of one row.

    python scripts/review_feedback.py --list
    python scripts/review_feedback.py --id 12 --label incorrect

Only reviewed rows are exported (docs/FEEDBACK.md). The reviewer may disagree with the user:
``label`` (user) and ``reviewed_label`` (owner) are both kept.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select  # noqa: E402

from app.db.models import Feedback  # noqa: E402
from app.db.session import get_sessionmaker  # noqa: E402

LABELS = ("correct", "incorrect", "unsure")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--id", type=int)
    ap.add_argument("--label", choices=LABELS)
    args = ap.parse_args(argv)
    with get_sessionmaker()() as db:
        if args.list or args.id is None:
            for fb in db.scalars(select(Feedback).where(Feedback.reviewed_at.is_(None))
                                 .order_by(Feedback.id)):  # fmt: skip
                print(f"{fb.id:>5} {fb.incident_id} {fb.hypothesis_id or '-':<3} {fb.label:<9} "
                      f"{(fb.note or '')[:60]}")  # fmt: skip
            return 0
        if not args.label:
            ap.error("--label is required with --id")
        fb = db.get(Feedback, args.id)
        if fb is None:
            print(f"no feedback row {args.id}")
            return 1
        fb.reviewed_label, fb.reviewed_at = args.label, func.now()
        db.commit()
        print(f"row {args.id}: user said {fb.label}, reviewed as {args.label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
