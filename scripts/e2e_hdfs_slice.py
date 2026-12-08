"""End-to-end run on a real HDFS slice: ingest -> parse -> sessionise -> score (I3).

    python scripts/e2e_hdfs_slice.py --lines 500000 [--batch 500] [--key KEY]

Needs the Compose stack up (api, worker with the ML image, db, redis) and active model versions
(``python ml/training/export_models.py --register --activate``). Reads data/raw/HDFS_v1/HDFS.log
from the first line of the TEST period (so no model saw these sessions in training), sends
``--lines`` lines through ``POST /v1/ingest`` in batches of ``--batch`` from one sequential
client, waits until the worker has parsed AND scored every batch, then:

* per-stage timings: ingest acknowledgement (client side), sessionise / parse / write (the
  ``stages_ms`` that ``process_batch`` returns), scoring (``score_sessions``' ``stages_ms``);
  lines per second per stage, per-batch p50/p95/max, and the end-to-end wall clock;
* memory: peak container memory of api/worker/db/redis (``docker stats`` every few seconds);
* validation (exit 1 if any fails): every batch processed and scored; every ``anomaly_scores``
  row carries an ACTIVE model version; for every block whose events are ALL inside the slice the
  online score equals the offline score saved by the final evaluation (atol 1e-9), for both
  served models; online decision quality on those complete blocks.

Writes reports/perf/e2e_HDFS_<lines>.json (the input of scripts/perf_report.py).
The key comes from --key or LOGSENTINEL_API_KEY; without either a fresh key is created in the DB.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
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
import numpy as np  # noqa: E402

RAW = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"
LABELS = ROOT / "data" / "raw" / "HDFS_v1" / "preprocessed" / "anomaly_label.csv"
FEATURES = ROOT / "data" / "processed" / "HDFS" / "features"
SCORES = ROOT / "reports" / "baselines" / "scores"
OUT = ROOT / "reports" / "perf"
SIZE = re.compile(r"([\d.]+)\s*([KMG]i?B)")
UNIT = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "KB": 1 / 1000, "MB": 1, "GB": 1000}


def hdfs_ts(line: str) -> datetime:
    return datetime.strptime(line[:13], "%y%m%d %H%M%S").replace(tzinfo=UTC)


def read_slice(start: datetime, n: int) -> tuple[list[str], int]:
    """``n`` lines from the first line stamped at or after ``start``; returns (lines, offset)."""
    out: list[str] = []
    stamp = start.strftime("%y%m%d %H%M%S")  # "yymmdd HHMMSS" sorts like the time it encodes
    with RAW.open(encoding="utf-8") as fh:
        for i, line in enumerate(fh):
            if out or line[:13] >= stamp:
                if not out:
                    first = i
                out.append(line.rstrip("\n"))
                if len(out) == n:
                    break
    return out, first


def stats(values: list[float]) -> dict:
    if not values:
        return {}
    s = sorted(values)
    return {
        "n": len(s),
        "sum": round(sum(s), 1),
        "p50": round(statistics.median(s), 1),
        "p95": round(s[min(len(s) - 1, round(0.95 * (len(s) - 1)))], 1),
        "max": round(s[-1], 1),
    }


class MemorySampler(threading.Thread):
    """Peak container memory (MiB) from ``docker stats``, sampled until stopped."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.peak: dict[str, float] = {}
        self.samples = 0
        self._halt = threading.Event()

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                out = subprocess.run(
                    ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}"],
                    capture_output=True, text=True, timeout=20, check=False,
                ).stdout  # fmt: skip
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            for row in out.splitlines():
                name, _, usage = row.partition("\t")
                m = SIZE.match(usage.strip())
                if "logsentinel" in name and m:
                    svc = name.split("-")[1] if "-" in name else name
                    mib = float(m.group(1)) * UNIT.get(m.group(2), 1)
                    self.peak[svc] = max(self.peak.get(svc, 0.0), mib)
            self.samples += 1
            self._halt.wait(3)

    def stop(self) -> dict[str, float]:
        self._halt.set()
        self.join(timeout=30)
        return {k: round(v, 1) for k, v in sorted(self.peak.items())}


def api_key(arg: str | None) -> str:
    if arg:
        return arg
    from app.core.security import generate_api_key, hash_api_key
    from app.db.models import ApiKey
    from app.db.session import get_sessionmaker

    key = generate_api_key()
    with get_sessionmaker()() as db:
        db.add(ApiKey(name=f"e2e-{datetime.now(UTC):%Y%m%d%H%M%S}", key_hash=hash_api_key(key)))
        db.commit()
    return key


def offline_scores() -> dict[str, dict[str, float]]:
    """Scores saved by the final evaluations, by block id, for the validation and test splits."""
    from app.ml.features import load_split

    out: dict[str, dict[str, float]] = {"logreg": {}, "lstm": {}}
    with np.load(SCORES / "HDFS_logreg.npz") as z:
        lr = {"val": z["val"], "test": z["test"]}
    for split in ("val", "test"):
        keys = load_split(FEATURES, split).keys.tolist()
        with np.load(SCORES / f"HDFS_lstm_seed0_{split}.npz") as z:
            lstm = z["scores"]
        out["logreg"].update(zip(keys, lr[split].tolist(), strict=True))
        out["lstm"].update(zip(keys, lstm.tolist(), strict=True))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--lines", type=int, default=500_000)
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--key", default=os.environ.get("LOGSENTINEL_API_KEY"))
    ap.add_argument("--drain-timeout", type=int, default=7200, help="seconds to wait for worker")
    args = ap.parse_args(argv)

    from rq.job import Job
    from sqlalchemy import func, select

    from app.core.config import get_settings
    from app.db.models import AnomalyScore, IngestBatch, ModelVersion, SessionEvent
    from app.db.session import get_sessionmaker
    from app.ml.features import load_split
    from app.ml.logformat import split_line
    from app.ml.registry import active_versions
    from app.workers.queue import job_id_for, make_queue_connection

    settings = get_settings()
    sessions = get_sessionmaker()
    redis = make_queue_connection(settings)
    with sessions() as db:
        active = {v.id: (v.name, v.version) for v in active_versions(db, settings.served_models)}
    if not active:
        print("no active model versions: run ml/training/export_models.py --register --activate")
        return 2
    print(f"active models: {sorted(active.values())}")
    if httpx.get(f"{args.url}/health", timeout=5).status_code != 200:
        print("API not healthy")
        return 2

    start = datetime.fromtimestamp(int(load_split(FEATURES, "test").start.min()), UTC)
    t = time.perf_counter()
    lines, offset = read_slice(start, args.lines)
    print(f"slice: {len(lines):,} lines from line {offset:,} ({start.isoformat()}), "
          f"read in {time.perf_counter() - t:.1f} s", flush=True)  # fmt: skip

    key = api_key(args.key)
    run = uuid.uuid4().hex[:8]
    mem = MemorySampler()
    mem.start()
    ack_ms: list[float] = []
    bids: list[str] = []
    codes: dict[int, int] = {}
    t_start = time.perf_counter()
    wall_start = datetime.now(UTC)
    with httpx.Client(base_url=args.url, headers={"X-API-Key": key}, timeout=60) as client:
        for i in range(0, len(lines), args.batch):
            chunk = lines[i : i + args.batch]
            body = {
                "source": "hdfs-e2e",
                "idempotency_key": f"e2e-{run}-{i // args.batch}",
                "events": [{"ts": hdfs_ts(x).isoformat(), "line": x} for x in chunk],
            }
            for _attempt in range(5):  # the rate limiter may answer 429: honour Retry-After
                t0 = time.perf_counter()
                resp = client.post("/v1/ingest", json=body)
                dt = (time.perf_counter() - t0) * 1000
                codes[resp.status_code] = codes.get(resp.status_code, 0) + 1
                if resp.status_code != 429:
                    break
                time.sleep(float(resp.headers.get("Retry-After", "1")))
            if resp.status_code != 202:
                print(f"ingest failed: {resp.status_code} {resp.text[:200]}")
                mem.stop()
                return 1
            ack_ms.append(dt)
            bids.append(resp.json()["batch_id"])
            if len(bids) % 100 == 0:
                print(f"  sent {len(bids)} batches", flush=True)
    t_ingested = time.perf_counter()
    print(f"ingest done: {len(lines):,} lines in {t_ingested - t_start:.1f} s", flush=True)

    # ---- wait for the worker: every batch processed, every scoring job finished ----------------
    ids = [uuid.UUID(b) for b in bids]
    pending_scores = set(bids)
    deadline = time.monotonic() + args.drain_timeout
    while time.monotonic() < deadline:
        with sessions() as db:
            unparsed = db.scalar(
                select(func.count()).where(
                    IngestBatch.id.in_(ids), IngestBatch.processed_at.is_(None)
                )
            )
        if unparsed == 0 and pending_scores:
            jobs = Job.fetch_many([f"score-{b}" for b in pending_scores], connection=redis)
            for b, job in zip(list(pending_scores), jobs, strict=True):
                if job is not None and job.get_status() in ("finished", "failed"):
                    pending_scores.discard(b)
        if unparsed == 0 and not pending_scores:
            break
        print(f"  waiting: {unparsed} batches to parse, {len(pending_scores)} to score", flush=True)
        time.sleep(10)
    t_done = time.perf_counter()
    peak = mem.stop()
    if pending_scores:
        print(f"timeout: {len(pending_scores)} batches not scored")
        return 1

    # ---- collect worker-side timings from the RQ job results ------------------------------------
    parse_jobs = Job.fetch_many([job_id_for(b) for b in bids], connection=redis)
    score_jobs = Job.fetch_many([f"score-{b}" for b in bids], connection=redis)
    stage: dict[str, list[float]] = {}
    failed = []
    job_spans = {"parse": [], "score": []}
    rescored_events = 0
    score_status: dict[str, int] = {}
    for kind, jobs in (("parse", parse_jobs), ("score", score_jobs)):
        for job in jobs:
            if job is None or job.get_status() != "finished":
                failed.append((kind, job.id if job else None))
                continue
            res = job.return_value() or {}
            job_spans[kind].append((job.started_at, job.ended_at))
            for name, ms in (res.get("stages_ms") or {}).items():
                stage.setdefault(f"{kind}.{name}", []).append(ms)
            stage.setdefault(f"{kind}.job_total", []).append(res.get("ms", 0.0))
            if kind == "score":
                rescored_events += res.get("events", 0)
                score_status[res.get("status", "?")] = (
                    score_status.get(res.get("status", "?"), 0) + 1
                )

    # ---- validation ------------------------------------------------------------------------
    checks: dict[str, bool] = {}
    with sessions() as db:
        n_scores = db.scalar(select(func.count()).select_from(AnomalyScore))
        bad_version = db.scalar(
            select(func.count())
            .select_from(AnomalyScore)
            .join(ModelVersion, ModelVersion.id == AnomalyScore.model_version_id)
            .where(~ModelVersion.active)
        )
        n_sessions = db.scalar(select(func.count(func.distinct(SessionEvent.session_key))))
        online: dict[int, dict[str, tuple[float, bool, int]]] = {}
        for k, vid, s, d, n in db.execute(
            select(AnomalyScore.session_key, AnomalyScore.model_version_id, AnomalyScore.score,
                   AnomalyScore.decision, AnomalyScore.n_events)
        ):  # fmt: skip
            online.setdefault(vid, {})[k] = (s, d, n)
    checks["no_failed_jobs"] = not failed
    checks["every_row_tagged_with_active_version"] = bad_version == 0 and n_scores > 0
    checks["every_session_scored_by_every_model"] = all(
        len(v) == n_sessions for v in online.values()
    ) and len(online) == len(active)

    # parity on blocks whose every event is inside the slice
    in_slice: dict[str, int] = {}
    for x in lines:
        for k in split_line(x).session_keys:
            in_slice[k] = in_slice.get(k, 0) + 1
    with np.load(ROOT / "data" / "processed" / "HDFS" / "sessions.npz") as z:
        full = dict(zip(z["keys"].tolist(), np.diff(z["offsets"]).tolist(), strict=True))
    offline = offline_scores()
    complete = sorted(k for k, n in in_slice.items() if full.get(k) == n and k in offline["logreg"])
    import csv

    labels = {r["BlockId"]: r["Label"] == "Anomaly" for r in csv.DictReader(LABELS.open())}
    parity = {}
    for vid, (name, _) in active.items():
        got = online.get(vid, {})
        diffs = [abs(got[k][0] - offline[name][k]) for k in complete if k in got]
        mism = sum(d > 1e-9 for d in diffs)
        parity[name] = {
            "compared": len(diffs),
            "mismatches": mism,
            "max_abs_diff": max(diffs, default=0.0),
        }
        checks[f"parity_{name}"] = mism == 0 and len(diffs) == len(complete)
    dec_vid = next(v for v, (n, _) in active.items() if n == settings.decision_model)
    tp = sum(online[dec_vid][k][1] and labels[k] for k in complete)
    fp = sum(online[dec_vid][k][1] and not labels[k] for k in complete)
    fn = sum((not online[dec_vid][k][1]) and labels[k] for k in complete)
    quality = {
        "complete_blocks": len(complete),
        "anomalous": sum(labels[k] for k in complete),
        "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }  # fmt: skip
    # Every scoring job must have scored its sessions. (anomaly_scores.batch_id is NOT a coverage
    # measure: the upsert moves it to the latest batch that re-scored the session.)
    checks["every_batch_scored"] = score_status.get("scored", 0) == len(bids)

    # ---- report ----------------------------------------------------------------------------
    n = len(lines)

    def span(pairs):  # type: ignore[no-untyped-def]
        ok = [(a, b) for a, b in pairs if a and b]
        return (max(b for _, b in ok) - min(a for a, _ in ok)).total_seconds() if ok else None

    per_stage = {k: stats(v) for k, v in sorted(stage.items())}
    lps = {k: round(n / (v["sum"] / 1000), 1) for k, v in per_stage.items() if v.get("sum")}
    lps["ingest.ack"] = round(n / (sum(ack_ms) / 1000), 1)
    report = {
        "dataset": "HDFS",
        "run": run,
        "started_at": wall_start.isoformat(),
        "lines": n,
        "batch": args.batch,
        "batches": len(bids),
        "slice_first_line": offset,
        "slice_start": start.isoformat(),
        "status_codes": codes,
        "ingest_ack_ms": stats(ack_ms),
        "worker_stage_ms": per_stage,
        "lines_per_s": lps,
        "wall_s": {
            "ingest": round(t_ingested - t_start, 1),
            "end_to_end": round(t_done - t_start, 1),
            "worker_parse_span": span(job_spans["parse"]),
            "worker_score_span": span(job_spans["score"]),
        },
        "rescored_events": rescored_events,
        "score_job_status": score_status,
        "sessions": n_sessions,
        "anomaly_score_rows": n_scores,
        "models": {name: ver for name, ver in active.values()},
        "memory_peak_mib": peak,
        "memory_samples": mem.samples,
        "parity": parity,
        "online_quality_complete_blocks": quality,
        "checks": checks,
        "failed_jobs": failed[:20],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"e2e_HDFS_{n}.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("lines_per_s", "wall_s", "memory_peak_mib",
                                             "parity", "online_quality_complete_blocks",
                                             "checks")}, indent=2))  # fmt: skip
    print(f"wrote {path.relative_to(ROOT).as_posix()}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
