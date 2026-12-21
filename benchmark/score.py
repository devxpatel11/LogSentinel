"""End-to-end root-cause evaluation on the fault-injection benchmark (N3).

    python benchmark/score.py --split dev                     # full pipeline, 16 dev incidents
    python benchmark/score.py --split dev --config memory     # L4: + similar past incidents (dev)
    python benchmark/score.py --split test --final            # ONCE: full pipeline on 24 test ones
    python benchmark/score.py --split test --final --config no_rag   # ablation (b), once
    python benchmark/score.py --report                        # tables only, from stored outputs

Inputs: data/benchmark/runs/<fault>-r<run>/{gt.json, bundle.json} (benchmark/run_all.py and
benchmark/detect.py). Outputs: one JSON line per incident in
reports/benchmark/outputs/<split>_<config>.jsonl (everything needed to score again without a
model), then the tables reports/benchmark/results.{json,md}.

Configurations: ``full`` (RAG + JUDGE), ``no_rag`` (DETECTIVE without runbooks), ``memory`` (full
+ similar past incidents; dev only). Two more are derived from the stored ``full`` outputs without
new model calls: ``no_judge`` (DETECTIVE's FIRST answer, before any JUDGE filtering or re-round)
and ``scout_only`` (category accuracy of SCOUT alone).

Scoring (protocol in docs/BENCHMARK.md, written before the test run):
* presented hypotheses = what a user would see: the hypotheses JUDGE kept (supported, or partial)
  in DETECTIVE's rank order; for ``no_judge`` all of DETECTIVE's first answer.
* top-1 = the first presented hypothesis matches the fault; top-3 = any presented one matches.
* match = the per-fault keyword rubric (demo/faults.py, written before any run), overridden by the
  manual check in benchmark/manual_check.csv where the reviewer filled in ``manual``.
* An undetected fault, a FALLBACK, or nothing kept counts as a miss: the denominator is always
  every incident of the split (24 on test).
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))

from faults import FAULTS  # noqa: E402

DATA = (ROOT / "data" / "benchmark").resolve()
OUT = ROOT / "reports" / "benchmark"
OUTPUTS = OUT / "outputs"
MANUAL = ROOT / "benchmark" / "manual_check.csv"
MANUAL_COLS = ["split", "config", "unit", "fault_id", "rank", "cause", "rubric", "manual", "note"]
RUN_CONFIGS = ("full", "no_rag", "memory")
SPLIT_RUNS = {"dev": (1, 2), "test": (3, 4, 5)}


# ---- inputs -------------------------------------------------------------------------------------
def units(split: str) -> list[dict]:
    """Every ground-truth unit of the split, detected or not (sorted: fault, run)."""
    rows = []
    for d in sorted((DATA / "runs").glob("*-r*")):
        gt_file = d / "gt.json"
        if not gt_file.exists():
            continue
        gt = json.loads(gt_file.read_text(encoding="utf-8"))
        if gt["run"] not in SPLIT_RUNS[split]:
            continue
        b = d / "bundle.json"
        rows.append(
            {
                "unit": d.name,
                "gt": gt,
                "bundle": json.loads(b.read_text(encoding="utf-8")) if b.exists() else None,
            }
        )
    return rows


def out_path(split: str, config: str) -> Path:
    return OUTPUTS / f"{split}_{config}.jsonl"


def load_outputs(split: str, config: str) -> list[dict]:
    p = out_path(split, config)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


# ---- running the pipeline ----------------------------------------------------------------------
def memory_items(dev_units: list[dict], embed_fn):  # type: ignore[no-untyped-def]
    """L4 memory for the ablation: every OTHER dev incident, with the injected fault's expected
    cause as its confirmed cause (the ground truth plays the person who confirmed it)."""
    from app.rag.incident import incident_query
    from app.rag.memory import PastIncident
    from app.schemas import EvidenceBundle

    items = []
    for u in dev_units:
        if u["bundle"] is None:
            continue
        bundle = EvidenceBundle.model_validate(u["bundle"]["bundle"])
        summary = incident_query(bundle, None)
        vec = embed_fn([summary], "document")[0]
        items.append((PastIncident(u["unit"], summary, u["gt"]["expected_cause"], 0.0), vec))
    return items


def run_config(split: str, config: str) -> list[dict]:
    from app.llm.client import call
    from app.orchestrator.jobs import outcome_values
    from app.orchestrator.machine import Deps, Limits, ListRecorder, Orchestrator
    from app.rag.embed import embed
    from app.rag.incident import RunbookRetriever, incident_query
    from app.rag.memory import similar_in_memory
    from app.schemas import EvidenceBundle

    todo = units(split)
    retriever = RunbookRetriever.from_index()
    llm = lambda role, msgs, schema, **kw: call(role, msgs, schema, sessions=None, **kw)  # noqa: E731
    deps = Deps(llm=llm, retrieve=retriever.retrieve, use_rag=config != "no_rag")
    mem = memory_items(todo, lambda t, k: embed(t, kind=k)) if config == "memory" else None
    rows = []
    for i, u in enumerate(todo, 1):
        gt = u["gt"]
        row = {
            "unit": u["unit"],
            "fault_id": gt["fault_id"],
            "run": gt["run"],
            "split": split,
            "config": config,
            "category_true": gt["category"],
            "detected": u["bundle"] is not None,
        }
        if u["bundle"] is None:
            rows.append(row | {"state": "NOT_DETECTED"})
            print(f"[{i}/{len(todo)}] {u['unit']} not detected", flush=True)
            continue
        bundle = EvidenceBundle.model_validate(u["bundle"]["bundle"])
        past_used: list = []
        if mem is not None:
            qv = embed([incident_query(bundle, None)], kind="query")[0]
            past_used = similar_in_memory(mem, qv, exclude=u["unit"])
            deps.past = lambda b, p=past_used: p
        orch = Orchestrator(deps, Limits())
        orch.recorder = ListRecorder()
        out = orch.run(bundle, u["bundle"]["max_score"])
        kept = [h for h, _ in out.aggregate.kept] if out.aggregate else []
        row |= {
            "state": out.state.value,
            "error": out.error,
            "seconds": out.seconds,
            "category": out.scout.category.value if out.scout else None,
            "runbook_ids": [c.id for c in out.chunks],
            "past_ids": [p.incident_id for p in past_used],
            "detective_first": [h.model_dump() for h in out.detective_first.hypotheses]
            if out.detective_first
            else [],
            "hypotheses": [h.model_dump() for h in out.detective.hypotheses]
            if out.detective
            else [],
            "verdicts": [v.model_dump() for v in out.verdicts.verdicts] if out.verdicts else [],
            "kept_ids": [h.id for h in kept],
            "report_source": out.report.source if out.report else None,
            "report": out.report.markdown if out.report else out.fallback_summary,
            "trace": [[e[0], e[1]] for e in orch.recorder.events],
            "db": outcome_values(out),
            "stats": out.stats,
        }
        rows.append(row)
        print(
            f"[{i}/{len(todo)}] {u['unit']} {out.state.value} cat={row['category']} "
            f"kept={row['kept_ids']} {out.seconds:.0f} s",
            flush=True,
        )
    return rows


# ---- scoring ------------------------------------------------------------------------------------
def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)]


def presented(row: dict, config: str) -> list[dict]:
    if config == "no_judge":
        return row.get("detective_first") or []
    by_id = {h["id"]: h for h in row.get("hypotheses") or []}
    return [by_id[i] for i in row.get("kept_ids") or [] if i in by_id]


def load_manual() -> dict[tuple[str, str, str, int], bool]:
    if not MANUAL.exists():
        return {}
    out = {}
    with MANUAL.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["manual"].strip().lower() in ("yes", "no"):
                out[(r["split"], r["config"], r["unit"], int(r["rank"]))] = r["manual"] == "yes"
    return out


def matches(split: str, config: str, row: dict, rank: int, cause: str, manual: dict) -> bool:
    key = (split, config, row["unit"], rank)
    return manual[key] if key in manual else FAULTS[row["fault_id"]].matches(cause)


def score(split: str, config: str, rows: list[dict], manual: dict) -> dict:
    n = len(rows)
    top1 = top3 = cat = 0
    disagree = 0
    per_fault: dict[str, dict[str, int]] = {}
    for r in rows:
        hyps = presented(r, config)[:3]
        hits = [matches(split, config, r, i, h["cause"], manual) for i, h in enumerate(hyps, 1)]
        disagree += sum(
            1
            for i, h in enumerate(hyps, 1)
            if (split, config, r["unit"], i) in manual
            and manual[(split, config, r["unit"], i)] != FAULTS[r["fault_id"]].matches(h["cause"])
        )
        t1, t3 = bool(hits and hits[0]), any(hits)
        c = r.get("category") == r["category_true"]
        top1, top3, cat = top1 + t1, top3 + t3, cat + c
        pf = per_fault.setdefault(r["fault_id"], {"n": 0, "top1": 0, "top3": 0, "category": 0})
        pf["n"] += 1
        pf["top1"] += t1
        pf["top3"] += t3
        pf["category"] += c
    secs = [r["seconds"] for r in rows if r.get("seconds")]
    return {
        "n": n,
        "top1": {"k": top1, "rate": round(top1 / n, 3) if n else 0, "wilson95": wilson(top1, n)},
        "top3": {"k": top3, "rate": round(top3 / n, 3) if n else 0, "wilson95": wilson(top3, n)},
        "category": {"k": cat, "rate": round(cat / n, 3) if n else 0, "wilson95": wilson(cat, n)},
        "detected": sum(1 for r in rows if r["detected"]),
        "fallback": sum(1 for r in rows if r.get("state") == "FALLBACK"),
        "median_s": round(statistics.median(secs), 1) if secs else None,
        "p90_s": round(sorted(secs)[int(0.9 * (len(secs) - 1))], 1) if secs else None,
        "manual_overrides_disagreeing_with_rubric": disagree,
        "per_fault": per_fault,
    }


def write_manual_template() -> int:
    """Add a row for every presented hypothesis not yet in the CSV (rubric pre-filled)."""
    have = set()
    rows = []
    if MANUAL.exists():
        with MANUAL.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        have = {(r["split"], r["config"], r["unit"], r["rank"]) for r in rows}
    added = 0
    for split in SPLIT_RUNS:
        for config in (*RUN_CONFIGS, "no_judge"):
            src = "full" if config == "no_judge" else config
            for r in load_outputs(split, src):
                for i, h in enumerate(presented(r, config)[:3], 1):
                    if (split, config, r["unit"], str(i)) in have:
                        continue
                    rows.append(
                        {
                            "split": split,
                            "config": config,
                            "unit": r["unit"],
                            "fault_id": r["fault_id"],
                            "rank": str(i),
                            "cause": h["cause"],
                            "rubric": "yes" if FAULTS[r["fault_id"]].matches(h["cause"]) else "no",
                            "manual": "",
                            "note": "",
                        }
                    )
                    added += 1
    MANUAL.parent.mkdir(parents=True, exist_ok=True)
    with MANUAL.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANUAL_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["split"], r["config"], r["unit"], r["rank"])))
    return added


def report() -> dict:
    manual = load_manual()
    res: dict = {"generated_at": time.strftime("%Y-%m-%d %H:%M"), "results": {}}
    for split in SPLIT_RUNS:
        full = load_outputs(split, "full")
        for config in (*RUN_CONFIGS, "no_judge", "scout_only"):
            src = "full" if config in ("no_judge", "scout_only") else config
            rows = full if src == "full" else load_outputs(split, src)
            if rows:
                res["results"][f"{split}/{config}"] = score(split, config, rows, manual)
    det = OUT / "detection.json"
    if det.exists():
        d = json.loads(det.read_text(encoding="utf-8"))
        ttd = sorted(r["time_to_detection_s"] for r in d["rows"] if r["detected"])
        res["detection"] = {
            "fp_healthy_second_half": d["fp_healthy_second_half"],
            "fp_run_prefixes": d["fp_run_prefixes"],
            "detected": d["detected"],
            "runs": d["runs"],
            "ttd_median_s": statistics.median(ttd) if ttd else None,
            "ttd_max_s": ttd[-1] if ttd else None,
        }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    (OUT / "results.md").write_text(to_md(res), encoding="utf-8")
    return res


def to_md(res: dict) -> str:
    def f(m: dict) -> str:
        return f"{m['k']}/{{n}} = {m['rate']:.2f} [{m['wilson95'][0]:.2f}, {m['wilson95'][1]:.2f}]"

    out = [
        "# Fault-injection benchmark: end-to-end results",
        "",
        f"Generated {res['generated_at']} by `python benchmark/score.py --report` from the "
        "stored outputs in reports/benchmark/outputs/. Brackets: 95% Wilson intervals. Every "
        "incident of the split is in the denominator (an undetected fault or a FALLBACK is a "
        "miss).",
        "",
        "| split / configuration | n | detected | top-1 | top-3 | category | median s | p90 s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for key, m in res["results"].items():
        cat = f(m["category"]).format(n=m["n"])
        if key.endswith("scout_only"):
            out.append(f"| {key} | {m['n']} | {m['detected']} | — | — | {cat} | — | — |")
            continue
        out.append(
            f"| {key} | {m['n']} | {m['detected']} | {f(m['top1']).format(n=m['n'])} | "
            f"{f(m['top3']).format(n=m['n'])} | {cat} | {m['median_s']} | {m['p90_s']} |"
        )
    if "detection" in res:
        d = res["detection"]
        out += [
            "",
            f"Detection: {d['detected']}/{d['runs']} faults detected; time to detection median "
            f"{d['ttd_median_s']:.1f} s, max {d['ttd_max_s']:.1f} s; false positives on unseen "
            f"healthy data: {d['fp_healthy_second_half']}; on the normal prefix of every run: "
            f"{d['fp_run_prefixes']}.",
        ]
    for key, m in res["results"].items():
        if key.endswith("scout_only"):
            continue
        out += [
            "",
            f"## {key}: per fault (top-1 / top-3 / category, of n)",
            "",
            "| fault | n | top-1 | top-3 | category |",
            "|---|---|---|---|---|",
        ]
        for fid, pf in sorted(m["per_fault"].items()):
            out.append(f"| {fid} | {pf['n']} | {pf['top1']} | {pf['top3']} | {pf['category']} |")
        out.append(
            f"\nFALLBACK: {m['fallback']}; manual decisions that overrode the rubric: "
            f"{m['manual_overrides_disagreeing_with_rubric']}."
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=list(SPLIT_RUNS))
    ap.add_argument("--config", choices=RUN_CONFIGS, default="full")
    ap.add_argument("--final", action="store_true", help="required for the test split (once)")
    ap.add_argument("--report", action="store_true", help="tables from stored outputs only")
    ap.add_argument(
        "--manual-template",
        action="store_true",
        help="add every presented hypothesis to benchmark/manual_check.csv",
    )
    args = ap.parse_args(argv)
    if args.manual_template:
        print(f"{write_manual_template()} rows added to {MANUAL.name}")
        return 0
    if not args.report:
        if args.split is None:
            ap.error("--split is required (or --report)")
        if args.split == "test" and not args.final:
            print("the test split is evaluated once: add --final")
            return 2
        if args.config == "memory" and args.split != "dev":
            print("the memory ablation (L4) runs on dev only")
            return 2
        p = out_path(args.split, args.config)
        if args.split == "test" and p.exists():
            print(f"test/{args.config} already evaluated ({p.name}); refusing")
            return 2
        rows = run_config(args.split, args.config)
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(r, default=str) + "\n" for r in rows), encoding="utf-8")
    res = report()
    print(to_md(res).split("\n## ")[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
