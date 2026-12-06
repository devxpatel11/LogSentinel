"""Build labelled sessions from the raw LogHub logs (E1).

    python ml/training/build_sessions.py --dataset HDFS
    python ml/training/build_sessions.py --dataset BGL --window 100
    python ml/training/build_sessions.py --dataset HDFS --limit 200000     # quick run

Parses every line with the configured parser (``--parser``, default from PARSER), groups events
into sessions (app/ml/sessions.py) and writes:

    data/processed/<DS>/sessions.npz       keys, start, label, offsets, events
    data/processed/<DS>/templates.json     template id -> template text
    data/processed/<DS>/sessions_meta.json counts, anomaly rate, parser, timings, checks
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.ml.parser import MemoryTemplateStore, get_parser  # noqa: E402
from app.ml.sessions import build_bgl, build_hdfs, write_meta  # noqa: E402

RAW = {"HDFS": ROOT / "data/raw/HDFS_v1/HDFS.log", "BGL": ROOT / "data/raw/BGL/BGL.log"}
HDFS_LABELS = ROOT / "data/raw/HDFS_v1/preprocessed/anomaly_label.csv"


def progress(lines, every: int = 1_000_000):  # type: ignore[no-untyped-def]
    t0 = time.perf_counter()
    for i, line in enumerate(lines, 1):
        if i % every == 0:
            rate = i / (time.perf_counter() - t0)
            print(f"  {i:>11,} lines  {rate:,.0f} lines/s", file=sys.stderr, flush=True)
        yield line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], required=True)
    ap.add_argument("--parser", choices=["own", "drain3"], default=None)
    ap.add_argument("--window", type=int, default=100, help="BGL events per window")
    ap.add_argument("--limit", type=int, default=None, help="only the first N lines")
    ap.add_argument("--out", type=Path, default=ROOT / "data/processed")
    args = ap.parse_args(argv)

    if args.parser is None:
        from app.core.config import get_settings

        args.parser = get_settings().parser
    store = MemoryTemplateStore()
    parser = get_parser(args.parser, store)

    def parse(content: str) -> int:
        return parser.parse(content).template_id

    t0 = time.perf_counter()
    with RAW[args.dataset].open(encoding="utf-8", errors="replace") as fh:
        lines = progress(islice(fh, args.limit))
        if args.dataset == "HDFS":
            with HDFS_LABELS.open(encoding="utf-8") as lf:
                labels = {r["BlockId"]: int(r["Label"] == "Anomaly") for r in csv.DictReader(lf)}
            sessions, stats = build_hdfs(lines, parse, labels)
            grouping = "block ID (all events naming the block, in log order)"
        else:
            sessions, stats = build_bgl(lines, parse, args.window)
            grouping = f"fixed windows of {args.window} consecutive events; anomalous if any alert"
    seconds = time.perf_counter() - t0

    out = args.out / args.dataset
    sessions.save(out / "sessions.npz")
    templates = {tid: text for (_, _cid), (tid, text) in store.rows.items()}
    (out / "templates.json").write_text(
        json.dumps(dict(sorted(templates.items())), indent=1), encoding="utf-8"
    )
    lengths = sessions.lengths()
    meta = {
        "dataset": args.dataset,
        "grouping": grouping,
        "parser": args.parser,
        "limit": args.limit,
        **stats,
        "anomalous_sessions": int(sessions.label.sum()),
        "anomaly_rate": round(float(sessions.label.mean()), 5) if len(sessions) else None,
        "templates": len(templates),
        "events_in_sessions": int(sessions.offsets[-1]),
        "session_length": {
            "min": int(lengths.min()),
            "median": float(sorted(lengths)[len(lengths) // 2]),
            "p95": int(sorted(lengths)[int(len(lengths) * 0.95)]),
            "max": int(lengths.max()),
        },
        "first_start": datetime.fromtimestamp(int(sessions.start.min()), UTC).isoformat(),
        "last_start": datetime.fromtimestamp(int(sessions.start.max()), UTC).isoformat(),
        "seconds": round(seconds, 1),
        "built": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if args.dataset == "BGL":
        meta["window"] = args.window
    write_meta(out / "sessions_meta.json", meta)
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
