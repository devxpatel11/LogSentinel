"""Chaos test (E3): ingest while killing the worker (or restarting Redis), then verify.

    python scripts/chaos_kill_worker.py --lines 50000                 # kill -9 the worker 3 times
    python scripts/chaos_kill_worker.py --lines 50000 --mode redis    # restart Redis 2 times

Needs the Compose stack running (api, worker, db, redis) and the host .env (127.0.0.1 URLs).
The client behaves like a real log shipper: on a network error or 5xx it resends the SAME batch with
the SAME idempotency key (safe, C1). Afterwards the script waits until every accepted batch is
processed (the sweeper may need ~1-2 minutes for jobs that were lost) and runs the checks of
scripts/verify_counts.py on this run's source only. Results: reports/reliability/chaos_<mode>.json.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from app.core.security import generate_api_key, hash_api_key  # noqa: E402
from app.db.models import ApiKey  # noqa: E402
from app.db.session import get_sessionmaker  # noqa: E402
from scripts.verify_counts import verify  # noqa: E402

HDFS = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"


def load_lines(n: int) -> list[str]:
    if HDFS.exists():
        with HDFS.open(encoding="utf-8", errors="replace") as fh:
            return [next(fh).rstrip("\n") for _ in range(n)]
    rng = random.Random(0)
    return [
        f"Received block blk_{rng.randint(1, 10**18)} of size {rng.randint(1, 10**8)}"
        for _ in range(n)
    ]


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=False, capture_output=True)


def chaos(mode: str, times: int, stop: threading.Event, events: list[str], t0: float) -> None:
    rng = random.Random()
    for _ in range(times):
        if stop.wait(rng.uniform(2.0, 5.0)):
            return
        if mode == "worker":
            compose("kill", "worker")  # SIGKILL: no clean shutdown, job left half done
            events.append(f"{time.perf_counter() - t0:6.1f}s kill worker")
            time.sleep(rng.uniform(1.0, 3.0))
            compose("start", "worker")
            events.append(f"{time.perf_counter() - t0:6.1f}s start worker")
        else:
            compose("restart", "redis")
            events.append(f"{time.perf_counter() - t0:6.1f}s restart redis")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--lines", type=int, default=50_000)
    ap.add_argument("--batch", type=int, default=1000)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--mode", choices=["worker", "redis"], default="worker")
    ap.add_argument("--times", type=int, default=3)
    ap.add_argument("--wait", type=int, default=600, help="max seconds to wait for processing")
    args = ap.parse_args(argv)

    run = uuid.uuid4().hex[:8]
    source = f"chaos-{args.mode}-{run}"
    key = generate_api_key()
    sessions = get_sessionmaker()
    with sessions() as db:
        db.add(ApiKey(name=f"chaos {run}", key_hash=hash_api_key(key)))
        db.commit()

    lines = load_lines(args.lines)
    batches = [lines[i : i + args.batch] for i in range(0, len(lines), args.batch)]
    stop, events, t0 = threading.Event(), [], time.perf_counter()
    chaos_thread = threading.Thread(target=chaos, args=(args.mode, args.times, stop, events, t0))
    chaos_thread.start()

    accepted = resends = 0
    with httpx.Client(base_url=args.url, timeout=10, headers={"X-API-Key": key}) as client:
        for n, chunk in enumerate(batches):
            now = datetime.now(UTC).isoformat()
            body = {
                "source": source,
                "idempotency_key": f"{run}-{n}",
                "events": [{"ts": now, "line": line} for line in chunk],
            }
            for attempt in range(30):
                try:
                    resp = client.post("/v1/ingest", json=body)
                    if resp.status_code == 202:
                        accepted += resp.json()["accepted"]
                        break
                    if resp.status_code < 500 and resp.status_code != 429:
                        raise SystemExit(f"batch {n}: unexpected {resp.status_code} {resp.text}")
                except httpx.TransportError:
                    pass
                resends += 1
                time.sleep(min(2.0, 0.2 * (attempt + 1)))
            else:
                raise SystemExit(f"batch {n} never accepted")
    ingest_s = time.perf_counter() - t0
    # Keep the chaos going until every planned kill/restart happened -- also while the worker
    # is still processing the backlog -- so a fast ingest cannot skip the failure injection.
    chaos_thread.join()
    compose("start", "worker")  # make sure it is up for the drain phase

    deadline = time.perf_counter() + args.wait
    while True:
        with sessions() as db:
            result = verify(db, source)
        if result["unprocessed_batches"] == 0 or time.perf_counter() > deadline:
            break
        time.sleep(3)
    result.update(
        {
            "mode": args.mode,
            "source": source,
            "lines_sent": len(lines),
            "client_accepted": accepted,
            "client_resends": resends,
            "ingest_seconds": round(ingest_s, 1),
            "until_all_processed_seconds": round(time.perf_counter() - t0, 1),
            "chaos_events": events,
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    )
    result["ok"] = result["ok"] and accepted == len(lines) == result["stored_events"]
    out = ROOT / "reports" / "reliability" / f"chaos_{args.mode}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
