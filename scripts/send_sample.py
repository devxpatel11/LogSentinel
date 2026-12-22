"""Send a slice of the real HDFS log through the public ingest API (Week 16 quick start).

    python scripts/send_sample.py --lines 20000 [--key KEY] [--url http://127.0.0.1:8000]

Reads data/raw/HDFS_v1/HDFS.log (download: docs/DATA.md) from --start-line (default: the first
line of the TEST period, 9,012,316, so the served models never trained on these sessions) and
posts it in batches of --batch. Only the API is used, so it works against the production profile,
whose database is not reachable from the host. Idempotency keys are derived from the source name
and the line numbers, so running the command twice stores nothing twice: events carry the time
they are sent, so a second run's batch differs from the stored one and the API answers 409 for
its key; the script counts such a batch as already sent by an earlier run and goes on (found in
the post-release manual run, docs/checks/demo_run.txt). After the worker has
parsed and scored the lines, live incident detection turns flagged sessions into incidents once
they have been quiet for INCIDENT_QUIET_SECONDS (default 120 s); see docs/DEPLOY.md.
The key comes from --key or the LOGSENTINEL_API_KEY environment variable.
"""

from __future__ import annotations

import argparse
import itertools
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
HDFS = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"


def batches(path: Path, start: int, lines: int, size: int):  # type: ignore[no-untyped-def]
    with path.open(encoding="utf-8", errors="replace") as fh:
        it = itertools.islice(fh, start, start + lines)
        first = start
        while chunk := [ln.rstrip("\n") for ln in itertools.islice(it, size)]:
            yield first, chunk
            first += len(chunk)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--lines", type=int, default=20_000)
    ap.add_argument("--start-line", type=int, default=9_012_316)
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("--source", default="hdfs-sample")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--key", default=os.environ.get("LOGSENTINEL_API_KEY"))
    args = ap.parse_args(argv)
    if not args.key:
        print("error: pass --key or set LOGSENTINEL_API_KEY", file=sys.stderr)
        return 2
    if not HDFS.exists():
        print(
            f"error: {HDFS.relative_to(ROOT)} not found (download it: docs/DATA.md)",
            file=sys.stderr,
        )
        return 2
    accepted = skipped = 0
    t0 = time.perf_counter()
    with httpx.Client(base_url=args.url, headers={"X-API-Key": args.key}, timeout=30) as client:
        for first, chunk in batches(HDFS, args.start_line, args.lines, args.batch):
            now = datetime.now(UTC).isoformat()
            body = {
                "source": args.source,
                "idempotency_key": f"{args.source}-{first}-{len(chunk)}",
                "events": [{"ts": now, "line": ln} for ln in chunk],
            }
            for attempt in range(5):  # a shipper resends the SAME batch on errors (safe, C1)
                try:
                    resp = client.post("/v1/ingest", json=body)
                except httpx.TransportError:
                    resp = None
                if resp is not None and resp.status_code == 202:
                    accepted += resp.json()["accepted"]  # a replay returns the original ack
                    break
                if resp is not None and resp.status_code == 409:
                    # Same key = same source and line range, stored by an earlier run of this
                    # command (only the send time differs). Nothing new is stored: skip it.
                    skipped += len(chunk)
                    break
                if resp is not None and resp.status_code < 500 and resp.status_code != 429:
                    print(f"error: HTTP {resp.status_code} {resp.text[:200]}", file=sys.stderr)
                    return 1
                time.sleep(2 * (attempt + 1))
            else:
                print(f"error: batch at line {first} was not accepted", file=sys.stderr)
                return 1
    secs = time.perf_counter() - t0
    print(f"acknowledged {accepted:,} lines from line {args.start_line:,} as {args.source!r} in "
          f"{secs:.1f} s")  # fmt: skip
    if skipped:
        print(
            f"skipped {skipped:,} lines already sent by an earlier run (HTTP 409, nothing stored)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
