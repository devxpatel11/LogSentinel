"""Pretend to be a busy server: append real HDFS log lines to a file, a few per second.

    python scripts/write_demo_log.py --out logs/demo.log [--rate 200] [--lines 20000]
        [--start-line 9012316]

Used to show scripts/tail_send.py working live (docs/DEPLOY.md): run this in one terminal and
tail_send.py --file logs/demo.log in another, then watch incidents appear in the web interface.
Lines come from data/raw/HDFS_v1/HDFS.log starting at the first line of the TEST period, so the
served models never trained on them. Each line is written and flushed on its own, like a real
program's log. Ctrl+C stops it.
"""

from __future__ import annotations

import argparse
import itertools
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HDFS = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"


def main(argv: list[str] | None = None, sleep=time.sleep) -> int:  # type: ignore[no-untyped-def]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--rate", type=float, default=200.0, help="lines per second")
    ap.add_argument("--lines", type=int, default=20_000)
    ap.add_argument("--start-line", type=int, default=9_012_316)
    ap.add_argument("--source-file", type=Path, default=HDFS, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if not args.source_file.exists():
        print("error: data/raw/HDFS_v1/HDFS.log not found (download it: docs/DATA.md)",
              file=sys.stderr)  # fmt: skip
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    pause = 1.0 / args.rate if args.rate > 0 else 0.0
    written = 0
    try:
        with args.source_file.open(encoding="utf-8", errors="replace") as src, \
                args.out.open("a", encoding="utf-8", newline="\n") as out:  # fmt: skip
            for line in itertools.islice(src, args.start_line, args.start_line + args.lines):
                out.write(line if line.endswith("\n") else line + "\n")
                out.flush()
                written += 1
                if pause:
                    sleep(pause)
    except KeyboardInterrupt:
        pass
    print(f"wrote {written:,} lines to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
