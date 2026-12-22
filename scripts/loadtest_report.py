"""Turn Locust ledgers into the Week 15 (P0) load-test numbers and check zero accepted-event loss.

    python scripts/loadtest_report.py reports/perf/locust_<run>.json [...] [--wait 1800]
        [--out reports/perf/load_p0.json]
    python scripts/loadtest_report.py report_r1.json report_r2.json ... --combine --out <summary>
        (per-run reports, each checked right after its run: the next run's reset empties the
        database, so the loss check cannot be repeated later)

Per ledger (one Locust run, written by tests/load/locustfile.py):
  * steady state = every request except the first WARMUP (default 20) batches by sequence number
    (TESTER review, Week 8: the first requests include connection setup);
  * throughput = lines acknowledged (HTTP 202) in the steady window / the window's wall time,
    from the first steady request's start to the last steady request's end;
  * ack latency p50 / p95 / p99 / max over steady requests (all statuses);
  * zero loss, checked against Postgres for every acknowledged batch: the batch row exists under
    its idempotency key, its accepted count equals the lines sent, and exactly that many events
    are stored. Then the pipeline invariants of scripts/verify_counts.py for the run's source,
    after waiting (up to --wait seconds) for the worker to process every batch; the wait is
    reported as the drain time.
Several ledgers: each metric's own median across the runs (``median``) with its min-max
(``range``); ``median_run`` names the run with the median steady throughput. Under a paced load
every run has nearly the same throughput, so that run's latencies are not the median latencies.
Targets: >= 1,000 lines/s sustained, p95 acknowledgement < 200 ms, zero loss.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]
TARGET_LPS = 1000
TARGET_P95_MS = 200.0


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile (same rule as scripts/loadtest_ingest.py)."""
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1))))
    return ordered[k]


def steady_stats(ledger: dict, warmup: int = 20) -> dict:
    reqs = sorted(ledger["requests"], key=lambda r: r["seq"])
    steady = [r for r in reqs if r["seq"] >= warmup]
    if not steady:
        raise ValueError("no requests after the warm-up")
    start = min(r["t"] for r in steady)
    end = max(r["t"] + r["ms"] / 1000 for r in steady)
    acked_lines = sum(r["lines"] for r in steady if r["status"] == 202)
    ms = [r["ms"] for r in steady]
    statuses: dict[str, int] = {}
    for r in steady:
        statuses[str(r["status"])] = statuses.get(str(r["status"]), 0) + 1
    return {
        "requests_total": len(reqs),
        "requests_steady": len(steady),
        "window_s": round(end - start, 1),
        "lines_per_s": round(acked_lines / (end - start), 1),
        "p50_ms": percentile(ms, 50),
        "p95_ms": percentile(ms, 95),
        "p99_ms": percentile(ms, 99),
        "max_ms": max(ms),
        "error_rate": round(sum(1 for r in steady if r["status"] != 202) / len(steady), 4),
        "statuses_steady": statuses,
    }


def acked_batches(ledger: dict) -> dict[str, int]:
    """idempotency key -> lines, for every request the server acknowledged with 202."""
    return {f"{ledger['run']}-{r['seq']}": r["lines"] for r in ledger["requests"]
            if r["status"] == 202}  # fmt: skip


def loss_check(acked: dict[str, int], db_batches: dict[str, tuple[int, int]]) -> dict:
    """Compare acknowledged batches with the database: key -> (accepted, stored events)."""
    missing = [k for k in acked if k not in db_batches]
    wrong_accepted = [k for k, n in acked.items() if k in db_batches and db_batches[k][0] != n]
    wrong_stored = [k for k, n in acked.items() if k in db_batches and db_batches[k][1] != n]
    return {
        "acked_batches": len(acked),
        "acked_lines": sum(acked.values()),
        "missing_batches": len(missing),
        "accepted_mismatch": len(wrong_accepted),
        "stored_mismatch": len(wrong_stored),
        "lost_lines": sum(acked[k] for k in missing)
        + sum(max(0, acked[k] - db_batches[k][1]) for k in wrong_stored),
        "unacked_but_stored_batches": len(set(db_batches) - set(acked)),
        "ok": not missing and not wrong_accepted and not wrong_stored,
    }


def db_batches(db, source: str) -> dict[str, tuple[int, int]]:
    from sqlalchemy import text

    rows = db.execute(
        text(
            "SELECT b.idempotency_key, b.accepted, (SELECT count(*) FROM log_events e "
            "WHERE e.batch_id = b.id) FROM ingest_batches b JOIN sources s ON s.id = b.source_id "
            "WHERE s.name = :s"
        ),
        {"s": source},
    ).all()
    return {k: (int(a), int(n)) for k, a, n in rows}


def check_run(ledger: dict, warmup: int, wait_s: int) -> dict:
    from verify_counts import verify  # scripts/ is on sys.path when run as a script

    from app.db.session import get_sessionmaker

    out = {"run": ledger["run"], "source": ledger["source"], "users": ledger.get("users"),
           "batch": ledger["batch"], "started": ledger["started"]}  # fmt: skip
    out.update(steady_stats(ledger, warmup))
    sessions = get_sessionmaker()
    t0 = time.time()
    while True:
        with sessions() as db:
            inv = verify(db, ledger["source"])
        if inv["unprocessed_batches"] == 0 or time.time() - t0 > wait_s:
            break
        time.sleep(15)
    out["drain_wait_s"] = round(time.time() - t0, 1)
    with sessions() as db:
        out["loss"] = loss_check(acked_batches(ledger), db_batches(db, ledger["source"]))
    out["invariants"] = inv
    out["meets_throughput"] = out["lines_per_s"] >= TARGET_LPS
    out["meets_p95"] = out["p95_ms"] < TARGET_P95_MS
    out["zero_loss"] = out["loss"]["ok"] and inv["ok"]
    return out


def summarise(runs: list[dict]) -> dict:
    ordered = sorted(runs, key=lambda r: r["lines_per_s"])
    median = ordered[len(ordered) // 2]
    keys = ("lines_per_s", "p50_ms", "p95_ms", "p99_ms", "max_ms", "error_rate")
    rng = {k: [min(r[k] for r in runs), max(r[k] for r in runs)] for k in keys}
    p95s = [r["p95_ms"] for r in runs]
    return {
        "runs": len(runs),
        "median_run": median["run"],
        "median": {k: statistics.median(r[k] for r in runs) for k in keys},  # per metric
        "range": rng,
        "p95_spread_vs_median": round((max(p95s) - min(p95s)) / statistics.median(p95s), 3),
        "all_zero_loss": all(r["zero_loss"] for r in runs),
        "all_meet_targets": all(r["meets_throughput"] and r["meets_p95"] for r in runs),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("ledgers", nargs="+", type=Path)
    ap.add_argument("--warmup", type=int, default=20, help="batches excluded from statistics")
    ap.add_argument("--wait", type=int, default=1800, help="max seconds to wait for processing")
    ap.add_argument("--out", type=Path)
    ap.add_argument(
        "--combine",
        action="store_true",
        help="the arguments are per-run reports written by --out (checked right after each run,\n"
        "before the next reset emptied the database): summarise them, no database access",
    )
    args = ap.parse_args(argv)
    if args.combine:
        runs = [r for p in args.ledgers for r in json.loads(p.read_text(encoding="utf-8"))["runs"]]
        result = {"targets": {"lines_per_s": TARGET_LPS, "p95_ms": TARGET_P95_MS},
                  "summary": summarise(runs), "runs": runs}  # fmt: skip
        print(json.dumps(result["summary"], indent=2))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        return 0 if result["summary"]["all_zero_loss"] else 1
    runs = []
    for p in args.ledgers:
        r = check_run(json.loads(p.read_text(encoding="utf-8")), args.warmup, args.wait)
        runs.append(r)
        print(
            f"{r['run']}: {r['lines_per_s']:,.0f} lines/s, p50/p95/p99 {r['p50_ms']}/{r['p95_ms']}/"
            f"{r['p99_ms']} ms, errors {r['error_rate']:.2%}, lost lines {r['loss']['lost_lines']},"
            f" invariants {'ok' if r['invariants']['ok'] else 'FAIL'}, drain {r['drain_wait_s']} s"
        )
    result = {"targets": {"lines_per_s": TARGET_LPS, "p95_ms": TARGET_P95_MS},
              "summary": summarise(runs), "runs": runs}  # fmt: skip
    print(json.dumps(result["summary"], indent=2))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["summary"]["all_zero_loss"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
