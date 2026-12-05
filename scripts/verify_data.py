"""A3 data verification: stream HDFS_v1 and BGL and check them against the LogHub table.

Reads files line by line (never the whole file), so memory use stays flat even for
the 1.5 GB HDFS log. Exit code is 0 only when every count matches.

Usage: python scripts/verify_data.py [--data-dir data/raw]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

EXPECTED = {"HDFS_v1": 11_175_629, "BGL": 4_747_963}  # LogHub README table
BLOCK_RE = re.compile(rb"blk_-?\d+")  # HDFS block ID: "blk_", optional minus, digits


def hdfs_stats(log: Path) -> dict[str, int]:
    """Lines and distinct block IDs in the HDFS log."""
    blocks: set[bytes] = set()
    lines = 0
    with log.open("rb") as f:
        for line in f:
            lines += 1
            blocks.update(BLOCK_RE.findall(line))
    return {"lines": lines, "distinct_blocks": len(blocks)}


def bgl_stats(log: Path) -> dict[str, float]:
    """Lines and share of alert lines (first field is not '-')."""
    lines = alerts = 0
    with log.open("rb") as f:
        for line in f:
            lines += 1
            if not line.startswith(b"- "):
                alerts += 1
    return {"lines": lines, "alert_lines": alerts, "alert_fraction": alerts / max(lines, 1)}


def label_rows(path: Path) -> dict[str, int]:
    """Rows per label in HDFS anomaly_label.csv (BlockId,Label)."""
    counts: dict[str, int] = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            counts[row["Label"]] = counts.get(row["Label"], 0) + 1
    return counts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data/raw", type=Path)
    args = ap.parse_args()
    ok = True

    hdfs = args.data_dir / "HDFS_v1" / "HDFS.log"
    s = hdfs_stats(hdfs)
    print(f"HDFS_v1 {hdfs}: {s}")
    ok &= s["lines"] == EXPECTED["HDFS_v1"]
    labels = next((args.data_dir / "HDFS_v1").rglob("anomaly_label.csv"), None)
    if labels:
        lc = label_rows(labels)
        print(f"HDFS_v1 labels {labels}: {lc} total={sum(lc.values())}")
        ok &= sum(lc.values()) == s["distinct_blocks"]
    else:
        print("HDFS_v1 label file anomaly_label.csv NOT FOUND")
        ok = False

    bgl = args.data_dir / "BGL" / "BGL.log"
    b = bgl_stats(bgl)
    print(f"BGL {bgl}: {b}")
    ok &= b["lines"] == EXPECTED["BGL"]

    print("RESULT:", "PASS" if ok else "FAIL (re-download before doing anything else)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
