"""Per-stage performance table + cProfile of the slowest stage (I3).

    python scripts/perf_report.py [--run reports/perf/e2e_HDFS_500000.json] [--batches 20]

Reads the JSON written by scripts/e2e_hdfs_slice.py (default: the largest run in reports/perf/),
names the slowest stage by lines per second, profiles that stage in-process with cProfile on
real batches of that run, writes reports/perf/profile_<stage>.txt, and replaces the block between
the I3-PERF markers in docs/PERFORMANCE.md with the per-stage table and the named bottleneck.

Stages (one sequential client, one worker process):
  ingest     POST /v1/ingest acknowledgement, client side (validation, insert, enqueue)
  sessionise header split + session-key extraction + session_events insert   (inside parsing job)
  parse      template mining (Drain3) + parser checkpoint                     (inside parsing job)
  score      fetch whole sessions, score with every active model, upsert      (scoring job)
Profiling re-runs ONLY idempotent work: score_sessions on already-scored batches (same rows), or
a fresh in-memory Drain3 parser on the run's lines. The dev database is not changed.
"""

from __future__ import annotations

import argparse
import cProfile
import io
import json
import pstats
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PERF = ROOT / "reports" / "perf"
DOC = ROOT / "docs" / "PERFORMANCE.md"
BEGIN, END = "<!-- I3-PERF:BEGIN -->", "<!-- I3-PERF:END -->"
STAGES = {  # stage -> (key in lines_per_s, key in worker_stage_ms / ack, what it covers)
    "ingest (ack)": ("ingest.ack", None, "HTTP request -> 202, client side"),
    "sessionise": ("parse.sessionise", "parse.sessionise", "split + keys + session_events"),
    "parse": ("parse.parse", "parse.parse", "Drain3 template mining + checkpoint"),
    "parse job (total)": ("parse.job_total", "parse.job_total", "whole process_batch job"),
    "score: fetch": ("score.fetch", "score.fetch", "load whole sessions from Postgres"),
    "score: logreg": ("score.score_logreg", "score.score_logreg", "template match + predict"),
    "score: lstm": ("score.score_lstm", "score.score_lstm", "template match + LSTM forward"),
    "score: write": ("score.write", "score.write", "upsert anomaly_scores"),
    "score job (total)": ("score.job_total", "score.job_total", "whole score_sessions job"),
}
GROUPS = {"ingest": "ingest.ack", "parse": "parse.job_total", "score": "score.job_total"}


def latest_run() -> Path:
    runs = [p for p in PERF.glob("e2e_HDFS_*.json") if p.stem.split("_")[-1].isdigit()]
    if not runs:
        raise SystemExit("no e2e run found: python scripts/e2e_hdfs_slice.py --lines 500000")
    return max(runs, key=lambda p: int(p.stem.split("_")[-1]))


def batch_ids(run: dict, n: int) -> list:
    """``n`` batches from the middle of the run (warm parser, sessions already growing)."""
    from sqlalchemy import select

    from app.db.models import IngestBatch
    from app.db.session import get_sessionmaker

    with get_sessionmaker()() as db:
        ids = list(
            db.scalars(
                select(IngestBatch.id)
                .where(IngestBatch.idempotency_key.like(f"e2e-{run['run']}-%"))
                .order_by(IngestBatch.created_at)
            )
        )
    mid = len(ids) // 2
    return ids[mid : mid + n]


def profile_score(run: dict, n: int) -> tuple[pstats.Stats, int]:
    from app.workers.scoring import preload_models, score_sessions

    preload_models()  # like the worker parent: load outside the measurement
    ids = batch_ids(run, n)
    pr = cProfile.Profile()
    pr.enable()
    for bid in ids:
        score_sessions(bid)
    pr.disable()
    return pstats.Stats(pr), len(ids) * run["batch"]


def profile_parse(run: dict, n: int) -> tuple[pstats.Stats, int]:
    from sqlalchemy import select

    from app.db.models import LogEvent
    from app.db.session import get_sessionmaker
    from app.ml.logformat import split_line
    from app.ml.parser import MemoryTemplateStore, get_parser

    ids = batch_ids(run, n)
    with get_sessionmaker()() as db:
        lines = list(
            db.scalars(
                select(LogEvent.raw_line).where(LogEvent.batch_id.in_(ids)).order_by(LogEvent.id)
            )
        )
    parser = get_parser("drain3", MemoryTemplateStore())
    pr = cProfile.Profile()
    pr.enable()
    for line in lines:
        parser.parse(split_line(line).content)
    parser.checkpoint()
    pr.disable()
    return pstats.Stats(pr), len(lines)


def top(stats: pstats.Stats, key: str, n: int = 15) -> str:
    buf = io.StringIO()
    stats.stream = buf  # type: ignore[attr-defined]
    stats.sort_stats(key).print_stats(n)
    text = buf.getvalue()
    return text.replace(str(ROOT), ".").replace(str(ROOT).replace("\\", "/"), ".")


def bottleneck(stats: pstats.Stats) -> tuple[str, float, float]:
    """The function with the largest OWN time (tottime): where the CPU actually goes."""
    rows = stats.stats  # type: ignore[attr-defined]
    total = sum(v[2] for v in rows.values())
    (file, line, func), v = max(rows.items(), key=lambda kv: kv[1][2])
    where = Path(file).name if file != "~" else "builtin"
    return f"{where}:{line}({func})", v[2], v[2] / total if total else 0.0


def markdown(run: dict, slowest: str, bott: tuple, prof_lines: int, before: dict | None) -> str:
    lps, ms = run["lines_per_s"], run["worker_stage_ms"]
    out = [
        f"Run `{run['run']}` ({run['started_at'][:19]}Z): **{run['lines']:,} HDFS lines** from the "
        f"start of the test period (file line {run['slice_first_line']:,}), {run['batches']:,} "
        f"batches of {run['batch']}, one sequential client, one worker. "
        f"End-to-end wall clock {run['wall_s']['end_to_end']:,.0f} s "
        f"(= {run['lines'] / run['wall_s']['end_to_end']:,.0f} lines/s through all stages); "
        f"{run['sessions']:,} sessions, {run['anomaly_score_rows']:,} anomaly_scores rows.",
        "",
        "| Stage | Covers | Lines/s | Per batch p50 / p95 / max (ms) |",
        "|---|---|---:|---|",
    ]
    for label, (lk, mk, what) in STAGES.items():
        if lk not in lps:
            continue
        s = run["ingest_ack_ms"] if mk is None else ms.get(mk, {})
        out.append(
            f"| {label} | {what} | {lps[lk]:,.0f} | "
            f"{s.get('p50', 0):,.1f} / {s.get('p95', 0):,.1f} / {s.get('max', 0):,.1f} |"
        )
    mem = ", ".join(f"{k} {v:,.0f} MiB" for k, v in run["memory_peak_mib"].items())
    q = run["online_quality_complete_blocks"]
    out += [
        "",
        f"Peak memory ({run['memory_samples']} `docker stats` samples): {mem}.",
        "",
        f"Scoring re-reads every stored event of each touched session: "
        f"{run['rescored_events']:,} events scored per model for {run['lines']:,} ingested lines "
        f"({run['rescored_events'] / run['lines']:.1f}x).",
        "",
        f"**Slowest stage: {slowest}.** cProfile on {prof_lines:,} lines of this run "
        f"(`reports/perf/profile_{slowest}.txt`): top own-time function **`{bott[0]}`** "
        f"({bott[1]:.2f} s, {bott[2]:.0%} of profiled time).",
        "",
        "Validation of the run: "
        + ", ".join(f"{k} {'PASS' if v else 'FAIL'}" for k, v in run["checks"].items())
        + f". Online = offline score on {run['parity']['logreg']['compared']:,} complete blocks "
        f"(max abs diff {max(p['max_abs_diff'] for p in run['parity'].values()):.1e}). "
        f"Decision model on those blocks: {q['tp']} TP / {q['fp']} FP / {q['fn']} FN "
        f"({q['anomalous']} anomalous).",
    ]
    if before:
        b, a = before["lines_per_s"], run["lines_per_s"]
        out += [
            "",
            "Before/after the model-preload fix (same 5,000-line smoke slice): score job "
            f"{b['score.job_total']:,.0f} -> {a['score.job_total']:,.0f} lines/s here; see "
            "'Bottleneck found and fixed' below.",
        ]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--run", type=Path, default=None)
    ap.add_argument("--batches", type=int, default=20, help="batches to profile")
    args = ap.parse_args(argv)
    path = args.run or latest_run()
    run = json.loads(path.read_text(encoding="utf-8"))
    if not all(run["checks"].values()):
        print(f"warning: the run has failed checks: {run['checks']}")
    group_lps = {g: run["lines_per_s"][k] for g, k in GROUPS.items() if k in run["lines_per_s"]}
    slowest = min(group_lps, key=group_lps.get)
    print(f"run {path.name}: lines/s per stage {group_lps} -> slowest: {slowest}")
    if slowest == "score":
        stats, n = profile_score(run, args.batches)
    elif slowest == "parse":
        stats, n = profile_parse(run, args.batches)
    else:
        stats, n = None, 0
        print("ingest is the slowest: profile the API (py-spy / uvicorn), not done in-process")
    bott = ("n/a", 0.0, 0.0)
    if stats is not None:
        bott = bottleneck(stats)
        prof = (
            f"cProfile of stage '{slowest}' on {n:,} lines of run {run['run']}\n\n"
            f"== by own time (tottime) ==\n{top(stats, 'tottime')}\n"
            f"== by cumulative time ==\n{top(stats, 'cumulative')}"
        )
        (PERF / f"profile_{slowest}.txt").write_text(prof, encoding="utf-8")
        print(f"bottleneck: {bott[0]} {bott[1]:.2f}s ({bott[2]:.0%})")
    before_path = PERF / "e2e_HDFS_5000_before_preload.json"
    before = json.loads(before_path.read_text()) if before_path.exists() else None
    md = markdown(run, slowest, bott, n, before)
    text = DOC.read_text(encoding="utf-8")
    if BEGIN in text:
        head, rest = text.split(BEGIN, 1)
        text = head + BEGIN + "\n" + md + END + rest.split(END, 1)[1]
        DOC.write_text(text, encoding="utf-8")
        print(f"updated {DOC.relative_to(ROOT).as_posix()}")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
