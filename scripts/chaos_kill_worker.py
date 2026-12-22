"""Chaos test (E3, P1): ingest while killing the worker / breaking Redis or Postgres, then verify.

    python scripts/chaos_kill_worker.py --lines 50000                 # kill -9 the worker 3 times
    python scripts/chaos_kill_worker.py --lines 50000 --mode redis    # restart Redis 2 times
    python scripts/chaos_kill_worker.py --lines 50000 --mode redis-down --times 1   # P1 (1):
        # Redis stopped for --down-seconds (default 60) during ingest, then started again
    python scripts/chaos_kill_worker.py --lines 50000 --mode postgres --times 2     # P1 (2):
        # Postgres restarted while batches are being ingested and processed
    COMPOSE_FILE=docker-compose.yml:docker/chaos-lowdisk.yml COMPOSE_PROJECT_NAME=lsdisk \
        python scripts/chaos_kill_worker.py --lines 100000 --mode low-disk --times 1 \
        --down-seconds 30   # P1 (5): TEST volume only (a size-limited tmpfs, see the override);
        # a ballast file fills it first; when the client sees the first failure the outage lasts
        # --down-seconds, then the ballast is deleted (the usual way to buy space back)
    python scripts/chaos_kill_worker.py --lines 200000 --mode redis-slow --times 1   # CRITIC #1:
        # Redis paused 1.5 s of every ~2 s (CLIENT PAUSE) for --down-seconds
    python scripts/chaos_kill_worker.py --lines 200000 --mode redis-oom --times 1    # CRITIC #2:
        # Redis full: maxmemory 1mb + noeviction refuses writes, reads still work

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


BALLAST = "/var/lib/postgresql/ballast"  # on the Postgres volume, outside PGDATA


def chaos(
    mode: str,
    times: int,
    stop: threading.Event,
    events: list[str],
    t0: float,
    down_s: int = 60,
    trouble: threading.Event | None = None,
) -> None:
    rng = random.Random()
    if mode == "low-disk":
        # the failure comes from the data itself: wait for the client's first refused batch
        if trouble is None or not trouble.wait(1800):
            events.append(f"{time.perf_counter() - t0:6.1f}s no failure seen (volume not full)")
            return
        events.append(f"{time.perf_counter() - t0:6.1f}s first failed batch (volume full)")
        time.sleep(down_s)
        compose("exec", "-T", "db", "rm", "-f", BALLAST)
        events.append(f"{time.perf_counter() - t0:6.1f}s ballast deleted")
        return
    for _ in range(times):
        if stop.wait(rng.uniform(2.0, 5.0)):
            return
        if mode == "worker":
            compose("kill", "worker")  # SIGKILL: no clean shutdown, job left half done
            events.append(f"{time.perf_counter() - t0:6.1f}s kill worker")
            time.sleep(rng.uniform(1.0, 3.0))
            compose("start", "worker")
            events.append(f"{time.perf_counter() - t0:6.1f}s start worker")
        elif mode == "redis-down":
            compose("stop", "redis")
            events.append(f"{time.perf_counter() - t0:6.1f}s stop redis")
            time.sleep(down_s)  # not interruptible on purpose: the outage lasts the full time
            compose("start", "redis")
            events.append(f"{time.perf_counter() - t0:6.1f}s start redis")
        elif mode == "redis-slow":  # CRITIC #1: Redis answers, but slowly (stalls 1.5 s of ~2 s)
            events.append(f"{time.perf_counter() - t0:6.1f}s redis slow")
            end = time.perf_counter() + down_s
            while time.perf_counter() < end:
                compose("exec", "-T", "redis", "redis-cli", "CLIENT", "PAUSE", "1500", "ALL")
                time.sleep(2.0)
            events.append(f"{time.perf_counter() - t0:6.1f}s redis normal")
        elif mode == "redis-oom":  # CRITIC #2: partial failure, reads work but writes are refused
            compose("exec", "-T", "redis", "redis-cli", "CONFIG", "SET", "maxmemory", "1mb")
            events.append(f"{time.perf_counter() - t0:6.1f}s redis full (maxmemory 1mb)")
            time.sleep(down_s)
            compose("exec", "-T", "redis", "redis-cli", "CONFIG", "SET", "maxmemory", "0")
            events.append(f"{time.perf_counter() - t0:6.1f}s redis memory limit removed")
        elif mode == "postgres":
            compose("restart", "db")
            events.append(f"{time.perf_counter() - t0:6.1f}s restart db")
        else:
            compose("restart", "redis")
            events.append(f"{time.perf_counter() - t0:6.1f}s restart redis")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--lines", type=int, default=50_000)
    ap.add_argument("--batch", type=int, default=1000)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    modes = ["worker", "redis", "redis-down", "redis-slow", "redis-oom", "postgres", "low-disk"]
    ap.add_argument("--mode", choices=modes, default="worker")
    ap.add_argument("--down-seconds", type=int, default=60, help="redis-down: outage length")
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
    trouble = threading.Event()  # set on the first refused or failed request
    statuses: dict[str, int] = {}
    chaos_thread = threading.Thread(
        target=chaos, args=(args.mode, args.times, stop, events, t0, args.down_seconds, trouble)
    )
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
                    statuses[str(resp.status_code)] = statuses.get(str(resp.status_code), 0) + 1
                    if resp.status_code == 202:
                        accepted += resp.json()["accepted"]
                        break
                    if resp.status_code < 500 and resp.status_code != 429:
                        raise SystemExit(f"batch {n}: unexpected {resp.status_code} {resp.text}")
                except httpx.TransportError:
                    statuses["transport_error"] = statuses.get("transport_error", 0) + 1
                trouble.set()
                resends += 1
                time.sleep(min(2.0, 0.2 * (attempt + 1)))
            else:
                raise SystemExit(f"batch {n} never accepted")
    ingest_s = time.perf_counter() - t0
    # Keep the chaos going until every planned kill/restart happened -- also while the worker
    # is still processing the backlog -- so a fast ingest cannot skip the failure injection.
    chaos_thread.join()
    compose("start", "redis", "db", "worker")  # make sure all are up for the drain phase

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
            "client_statuses": statuses,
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
