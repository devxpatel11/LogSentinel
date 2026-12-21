"""Detection step of the fault-injection benchmark (N0/N2): window detector -> incident -> bundle.

    python benchmark/detect.py            # fit on healthy, measure false positives, bundle all runs

1. Fit ``app.ml.window_detector`` on the FIRST 30 minutes of data/benchmark/healthy/app.log
   (healthy only). The model is saved to data/benchmark/window_model.json.
2. False-positive rate on healthy data the detector never saw: (a) the SECOND 30 minutes of the
   healthy reference; (b) the normal-traffic prefix of every run (stack reset -> fault start).
   Reported per 30 s window and per hour.
3. For every run: detect incidents over the whole log; the incident for the fault is the first
   incident with a flagged window between fault start and fault end + 60 s (the recovery
   period). Time to detection = end of its first flagged window - fault start. The bundle
   (Week 10 builder, 1500-token budget) is saved as bundle.json next to the log; detection.json
   records every flagged window. A run without a matching incident is a detection miss.
Writes reports/benchmark/detection.json and .md. Deterministic: no LLM, no randomness.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.incidents.bundle import build_bundle  # noqa: E402
from app.llm.tokens import estimate_tokens  # noqa: E402
from app.ml.window_detector import detect_incidents, fit, parse_lines  # noqa: E402

DATA = (ROOT / "data" / "benchmark").resolve()
OUT = ROOT / "reports" / "benchmark"
FIT_MINUTES = 30
MATCH_AFTER = timedelta(seconds=60)


def read(path: Path):  # type: ignore[no-untyped-def]
    return list(parse_lines(path.read_text(encoding="utf-8", errors="replace").splitlines()))


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def fp_summary(verdicts) -> dict:  # type: ignore[no-untyped-def]
    n = len(verdicts)
    flagged = [v for v in verdicts if v.flagged]
    hours = n * 30 / 3600
    return {"windows": n, "flagged": len(flagged),
            "rate_per_window": round(len(flagged) / n, 4) if n else None,
            "per_hour": round(len(flagged) / hours, 2) if hours else None,
            "reasons": sorted({r for v in flagged for r in v.reasons})}  # fmt: skip


def main() -> int:
    healthy = read(DATA / "healthy" / "app.log")
    t0 = healthy[0].ts
    cut = t0 + timedelta(minutes=FIT_MINUTES)
    model = fit([ln for ln in healthy if ln.ts < cut])
    model.save(DATA / "window_model.json")
    _, held = detect_incidents(model, [ln for ln in healthy if ln.ts >= cut], "healthy2",
                               start=cut)  # fmt: skip
    held = held[1:-1]  # first/last windows are partial (capture boundaries)
    prefix_verdicts, rows = [], []
    for d in sorted((DATA / "runs").glob("*-r*")):
        gt_file = d / "gt.json"
        if not gt_file.exists():
            continue
        gt = json.loads(gt_file.read_text(encoding="utf-8"))
        lines = read(d / "app.log")
        start, end = ts(gt["start"]), ts(gt["end"])
        incidents, verdicts = detect_incidents(model, lines, d.name)
        first_win = verdicts[0].start if verdicts else start
        prefix_verdicts += [v for v in verdicts[1:]  # skip the partial first window
                            if v.start + timedelta(seconds=model.window_s) <= start]  # fmt: skip
        match, ttd = None, None
        for inc in sorted(incidents, key=lambda i: min(s.start for s in i.sessions)):
            wins = sorted(datetime.strptime(s.session_id.rsplit(":w", 1)[1], "%Y%m%dT%H%M%S")
                          .replace(tzinfo=start.tzinfo) for s in inc.sessions)  # fmt: skip
            hits = [
                w
                for w in wins
                if w + timedelta(seconds=model.window_s) > start and w <= end + MATCH_AFTER
            ]
            if hits:
                match = inc
                ttd = (hits[0] + timedelta(seconds=model.window_s) - start).total_seconds()
                break
        row = {"unit": d.name, "fault_id": gt["fault_id"], "run": gt["run"], "split": gt["split"],
               "incidents_in_run": len(incidents), "detected": match is not None,
               "time_to_detection_s": ttd,
               "flagged_windows": [{"start": v.start.isoformat(), "reasons": v.reasons,
                                    "score": v.score, "lines": v.n_lines}
                                   for v in verdicts if v.flagged],
               "first_window": first_win.isoformat()}  # fmt: skip
        if match is not None:
            bundle = build_bundle(match, model.rarity(), estimate_tokens)
            max_score = max(s.score for s in match.sessions)
            (d / "bundle.json").write_text(
                json.dumps(
                    {"max_score": max_score, "bundle": bundle.model_dump(mode="json")}, indent=1
                )
                + "\n",
                encoding="utf-8",
            )
            row |= {"incident_id": bundle.incident_id, "bundle_lines": len(bundle.lines),
                    "max_score": max_score}  # fmt: skip
        else:
            (d / "bundle.json").unlink(missing_ok=True)
        (d / "detection.json").write_text(json.dumps(row, indent=1) + "\n", encoding="utf-8")
        rows.append(row)
    res = {
        "model": {
            "window_s": model.window_s,
            "fit_windows": model.n_windows,
            "templates": len(model.template_counts),
            "max_bad": model.max_bad,
            "median_volume": model.median_volume,
        },  # fmt: skip
        "fp_healthy_second_half": fp_summary(held),
        "fp_run_prefixes": fp_summary(prefix_verdicts),
        "runs": len(rows),
        "detected": sum(r["detected"] for r in rows),
        "rows": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "detection.json").write_text(json.dumps(res, indent=1, default=str) + "\n", "utf-8")
    md = ["# Detection on the fault-injection benchmark", "",
          f"Window model: {res['model']}", "",
          "| healthy data (never used for fitting) | windows | flagged | per window | per hour |",
          "|---|---|---|---|---|"]  # fmt: skip
    for k, lbl in (("fp_healthy_second_half", "healthy reference, minutes 30-60"),
                   ("fp_run_prefixes", "normal prefix of every run")):  # fmt: skip
        f = res[k]
        md.append(
            f"| {lbl} | {f['windows']} | {f['flagged']} | {f['rate_per_window']} "
            f"| {f['per_hour']} |"
        )
    md += ["", f"Runs with a detected incident: {res['detected']}/{res['runs']}.", "",
           "| unit | split | detected | time to detection (s) | incidents in run | bundle lines |",
           "|---|---|---|---|---|---|"]  # fmt: skip
    for r in rows:
        md.append(f"| {r['unit']} | {r['split']} | {r['detected']} | {r['time_to_detection_s']} | "
                  f"{r['incidents_in_run']} | {r.get('bundle_lines', '-')} |")  # fmt: skip
    (OUT / "detection.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:9]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
