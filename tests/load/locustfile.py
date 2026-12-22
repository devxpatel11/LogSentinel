"""Week 15 (P0) ingest load test: concurrent clients posting batches of 500 real HDFS lines.

    locust -f tests/load/locustfile.py --headless -u 20 -r 5 -t 5m --host http://localhost:8000

Environment (all optional except the key):
    LOGSENTINEL_API_KEY   ingest key (required)
    LOAD_BATCH            lines per request (default 500)
    LOAD_RPS_PER_USER     requests per second per simulated client (default 0.25: 20 clients offer
                          5 requests/s = 2,500 lines/s, 2.5x the 1,000 lines/s target and half the
                          default rate limit of 600 requests/minute per key)
    LOAD_START_LINE       first line of data/raw/HDFS_v1/HDFS.log to replay (default 9,012,316:
                          the start of the test period, the same slice as the Week 8 run)
    LOAD_LEDGER           where to write the client ledger (default reports/perf/locust_<run>.json)

Lines are replayed in their original order from one shared cursor (TESTER review, Week 8: real
lines, not synthetic ones). Every request has a unique idempotency key. The ledger records each
request's start time, latency and status, and the lines the server acknowledged with 202, so
scripts/loadtest_report.py can compute steady-state percentiles and check zero loss against the
database. Locust's own statistics are printed too, but the ledger is the source of truth.
"""

from __future__ import annotations

import itertools
import json
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from locust import HttpUser, constant_throughput, events, task

ROOT = Path(__file__).resolve().parents[2]
HDFS = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"
BATCH = int(os.environ.get("LOAD_BATCH", "500"))
RPS_PER_USER = float(os.environ.get("LOAD_RPS_PER_USER", "0.25"))
START_LINE = int(os.environ.get("LOAD_START_LINE", "9012316"))
RUN = os.environ.get("LOAD_RUN_ID") or uuid.uuid4().hex[:8]
SOURCE = f"locust-{RUN}"
LEDGER = Path(os.environ.get("LOAD_LEDGER") or ROOT / "reports" / "perf" / f"locust_{RUN}.json")

_state: dict = {"lines": None, "seq": itertools.count(), "requests": [], "t0": None}


def _open_lines():
    """Yield HDFS lines from START_LINE on, wrapping to START_LINE at the end of the file."""
    while True:
        with HDFS.open(encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i >= START_LINE and line.strip():
                    yield line.rstrip("\n")


def next_batch(n: int) -> list[str]:
    return list(itertools.islice(_state["lines"], n))


@events.test_start.add_listener
def _start(environment, **_kw) -> None:
    if not os.environ.get("LOGSENTINEL_API_KEY"):
        raise SystemExit("set LOGSENTINEL_API_KEY")
    if not HDFS.exists():
        raise SystemExit(f"missing {HDFS.relative_to(ROOT)} (see docs/DATA.md)")
    _state["lines"] = _open_lines()
    next_batch(1)  # position the cursor (skipping to START_LINE takes a few seconds) before users
    _state["t0"] = time.time()


@events.test_stop.add_listener
def _stop(environment, **_kw) -> None:
    reqs = _state["requests"]
    acked = [r for r in reqs if r["status"] == 202]
    statuses: dict[str, int] = {}
    for r in reqs:
        statuses[str(r["status"])] = statuses.get(str(r["status"]), 0) + 1
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(
        json.dumps(
            {
                "run": RUN,
                "source": SOURCE,
                "batch": BATCH,
                "rps_per_user": RPS_PER_USER,
                "start_line": START_LINE,
                "users": environment.runner.target_user_count if environment.runner else None,
                "host": environment.host,
                "started": datetime.fromtimestamp(_state["t0"] or time.time(), UTC).isoformat(),
                "acked_batches": len(acked),
                "acked_lines": sum(r["lines"] for r in acked),
                "statuses": statuses,
                "requests": reqs,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"ledger: {LEDGER} ({len(reqs)} requests, {len(acked)} acknowledged)")


class IngestClient(HttpUser):
    wait_time = constant_throughput(RPS_PER_USER)

    def on_start(self) -> None:
        self.client.headers["X-API-Key"] = os.environ["LOGSENTINEL_API_KEY"]

    @task
    def ingest(self) -> None:
        seq = next(_state["seq"])
        lines = next_batch(BATCH)
        now = datetime.now(UTC).isoformat()
        body = {
            "source": SOURCE,
            "idempotency_key": f"{RUN}-{seq}",
            "events": [{"ts": now, "line": ln} for ln in lines],
        }
        started = time.time()
        t = time.perf_counter()
        with self.client.post(
            "/v1/ingest", json=body, name="/v1/ingest", catch_response=True
        ) as resp:
            ms = (time.perf_counter() - t) * 1000
            if resp.status_code == 202:
                resp.success()
            else:
                resp.failure(f"HTTP {resp.status_code}")
        _state["requests"].append(
            {
                "seq": seq,
                "t": round(started, 3),
                "ms": round(ms, 1),
                "status": resp.status_code,
                "lines": len(lines),
            }
        )
