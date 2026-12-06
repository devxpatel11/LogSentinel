"""Baseline ingest throughput (C1/C-CHECK).

    python scripts/loadtest_ingest.py --lines 20000 --batch 500 [--key KEY] [--url URL]

Sends real HDFS lines (cycled from data/samples/HDFS_2k.log) one batch at a time from a single
client and reports lines/s plus p50/p95 acknowledgement latency. Sequential on purpose: this is the
single-request-path baseline the masterbook asks for; Week 15 measures concurrency with Locust.
The key comes from --key or the LOGSENTINEL_API_KEY environment variable.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "samples" / "HDFS_2k.log"


def load_lines() -> list[str]:
    if SAMPLE.exists():
        lines = [ln for ln in SAMPLE.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if lines:
            return lines
    return [
        f"081109 203615 148 INFO dfs.DataNode$PacketResponder: synthetic line {i}"
        for i in range(2000)
    ]


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1))))
    return ordered[k]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--lines", type=int, default=20000)
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--key", default=os.environ.get("LOGSENTINEL_API_KEY"))
    ap.add_argument("--source", default="loadtest")
    args = ap.parse_args(argv)
    if not args.key:
        print("error: pass --key or set LOGSENTINEL_API_KEY", file=sys.stderr)
        return 2

    sample = load_lines()
    run = uuid.uuid4().hex[:8]
    latencies: list[float] = []
    sent = 0
    statuses: dict[int, int] = {}
    now = datetime.now(UTC).isoformat()
    with httpx.Client(base_url=args.url, headers={"X-API-Key": args.key}, timeout=30) as client:
        t0 = time.perf_counter()
        b = 0
        while sent < args.lines:
            n = min(args.batch, args.lines - sent)
            events = [{"ts": now, "line": sample[(sent + i) % len(sample)]} for i in range(n)]
            body = {"source": args.source, "idempotency_key": f"lt-{run}-{b}", "events": events}
            t = time.perf_counter()
            resp = client.post("/v1/ingest", json=body)
            latencies.append((time.perf_counter() - t) * 1000)
            statuses[resp.status_code] = statuses.get(resp.status_code, 0) + 1
            if resp.status_code != 202:
                print(f"batch {b}: HTTP {resp.status_code} {resp.text[:200]}", file=sys.stderr)
                return 1
            sent += n
            b += 1
        elapsed = time.perf_counter() - t0

    print(f"lines={sent} batch={args.batch} requests={b} elapsed_s={elapsed:.2f}")
    print(f"throughput_lines_per_s={sent / elapsed:.0f}")
    print(
        f"ack_latency_ms p50={statistics.median(latencies):.1f} "
        f"p95={percentile(latencies, 95):.1f} max={max(latencies):.1f}"
    )
    print(f"status_counts={statuses}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
