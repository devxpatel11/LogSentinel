"""Export REVIEWED feedback as an evaluation dataset (O2): ``python scripts/export_feedback.py
--out data/feedback.jsonl``. Policy and schema: docs/FEEDBACK.md, app/feedback_export.py."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db.session import get_sessionmaker  # noqa: E402
from app.feedback_export import export  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(args.out.suffix + ".tmp")
    with get_sessionmaker()() as db, tmp.open("w", encoding="utf-8", newline="\n") as fh:
        n = export(db, fh)
    tmp.replace(args.out)  # never leave a half-written export behind
    print(f"exported {n} reviewed feedback rows to {args.out.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
