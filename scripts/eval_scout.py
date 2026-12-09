"""Evaluate SCOUT on the labelled triage benchmark (K4).

    python scripts/eval_scout.py --split dev [--tag v1] [--limit N]
    python scripts/eval_scout.py --split heldout --final       # ONCE; refuses a second run
    python scripts/eval_scout.py --injection                    # 10 injection logs vs clean
    python scripts/eval_scout.py --injection FILE.json          # other cases (e.g. red team)
    python scripts/eval_scout.py --smoke 20                     # K2: first 20 dev bundles
    python scripts/eval_scout.py --rescore dev_v1               # same answers, current labels
    python scripts/eval_scout.py --intervals heldout_final      # add bootstrap CIs to a saved run

Needs data/processed/triage/bundles.jsonl (scripts/build_triage_benchmark.py) and Ollama.
Metrics: macro-F1 over the classes present in the gold labels (sklearn ``f1_score``), per-class
recall and precision, accuracy, schema-valid rate after <= 2 retries (= not fallback) with a 95%
Wilson interval, first-attempt valid rate, median / p95 latency per bundle, confusion matrix,
95% bootstrap intervals for macro-F1 and accuracy (``intervals``: 2,000 resamples of the
bundles, seed 0; percentile method) and a 95% Wilson interval for each class's recall.
Dev excludes the bundles used as few-shot examples. Writes reports/scout/<split>_<tag>.json/.md.
Every result records ``prompt_sha256``: a hash of scout.md, the user template and the few-shot
files, so each number is tied to the exact prompt version that produced it.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.llm.client import LLMUnavailable  # noqa: E402
from app.llm.scout import PROMPTS, run_scout  # noqa: E402
from app.schemas import EvidenceBundle  # noqa: E402

BUNDLES = ROOT / "data" / "processed" / "triage" / "bundles.jsonl"
LABELS = ROOT / "benchmark" / "triage" / "labels.csv"
OUT = ROOT / "reports" / "scout"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion k/n (better than p +- 1.96 SE near 0 or 1)."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def intervals(gold: list[str], pred: list[str], reps: int = 2000, seed: int = 0) -> dict:
    """95% percentile-bootstrap intervals for macro-F1 and accuracy (resample bundles).

    Each resample is scored exactly like the point estimate (macro-F1 over the classes present
    in that resample's gold labels), so small classes that drop out do not count as F1 = 0.
    """
    import numpy as np
    from sklearn.metrics import f1_score

    rng = np.random.default_rng(seed)
    g, q = np.array(gold), np.array(pred)
    f1s, accs = [], []
    for _ in range(reps):
        i = rng.integers(0, len(g), len(g))
        gi, qi = g[i], q[i]
        f1s.append(f1_score(gi, qi, labels=sorted(set(gi)), average="macro", zero_division=0))
        accs.append(float((gi == qi).mean()))
    pct = lambda xs: [float(np.percentile(xs, 2.5)), float(np.percentile(xs, 97.5))]  # noqa: E731
    recall_ci = {
        c: list(wilson(int(((g == c) & (q == c)).sum()), int((g == c).sum())))
        for c in sorted(set(gold))
    }  # per-class recall: Wilson, k = hits of n gold
    return {"macro_f1_ci": pct(f1s), "accuracy_ci": pct(accs), "recall_ci": recall_ci,
            "bootstrap": {"reps": reps, "seed": seed,
                          "method": "percentile, resampling bundles"}}  # fmt: skip


def load(split: str) -> list[tuple[dict, EvidenceBundle]]:
    rows = {r["incident_id"]: r for r in csv.DictReader(LABELS.open(encoding="utf-8"))}
    shots = {json.loads(f.read_text(encoding="utf-8"))["bundle"]["incident_id"]
             for f in (PROMPTS / "scout_examples").glob("*.json")}  # fmt: skip
    out = []
    for line in BUNDLES.read_text(encoding="utf-8").splitlines():
        b = EvidenceBundle.model_validate_json(line)
        r = rows[b.incident_id]
        if r["split"] == split and b.incident_id not in shots:
            out.append((r, b))
    return out


def metrics(gold: list[str], pred: list[str], outs: list, secs: list[float]) -> dict:  # type: ignore[type-arg]
    from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

    classes = sorted(set(gold))
    p, r, f, s = precision_recall_fscore_support(gold, pred, labels=classes, zero_division=0)
    n = len(outs)
    valid = sum(not o.fallback for o in outs)
    first = sum((not o.fallback) and o.attempts == 1 for o in outs)
    every = sorted(set(gold) | set(pred))
    return {
        "n": n,
        "macro_f1": float(f1_score(gold, pred, labels=classes, average="macro", zero_division=0)),
        "accuracy": sum(g == q for g, q in zip(gold, pred, strict=True)) / n,
        "per_class": {c: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]),
                          "support": int(s[i])} for i, c in enumerate(classes)},  # fmt: skip
        "schema_valid": valid / n, "schema_valid_ci": wilson(valid, n),
        "first_attempt_valid": first / n, "fallbacks": n - valid,
        "latency_s": {"median": statistics.median(secs),
                      "p95": sorted(secs)[min(n - 1, round(0.95 * (n - 1)))], "max": max(secs)},
        "confusion": {"labels": every,
                      "matrix": confusion_matrix(gold, pred, labels=every).tolist()},
        "predicted_counts": dict(Counter(pred)),
        **intervals(gold, pred),
    }  # fmt: skip


def to_md(res: dict) -> str:
    m = res["metrics"]
    lo, hi = m["schema_valid_ci"]
    ci = ""
    if "macro_f1_ci" in m:
        (fl, fh), (al, ah) = m["macro_f1_ci"], m["accuracy_ci"]
        ci = f" (95% bootstrap CI macro-F1 [{fl:.3f}, {fh:.3f}], accuracy [{al:.3f}, {ah:.3f}])"
    lines = [
        f"SCOUT ({res['model']}) on **{res['split']}** ({m['n']} bundles, tag `{res['tag']}`): "
        f"macro-F1 **{m['macro_f1']:.3f}**, accuracy {m['accuracy']:.3f}, schema-valid after <= 2 "
        f"retries {m['schema_valid']:.1%} [95% Wilson {lo:.1%}, {hi:.1%}] (first attempt "
        f"{m['first_attempt_valid']:.1%}), latency median {m['latency_s']['median']:.1f} s / p95 "
        f"{m['latency_s']['p95']:.1f} s. Prompt version `{res.get('prompt_sha256', '?')}`.{ci}",
        "",
        "| Class | Support | Precision | Recall [95% Wilson] | F1 |",
        "|---|---:|---:|---:|---:|",
    ]
    for c, v in m["per_class"].items():
        rci = m.get("recall_ci", {}).get(c)
        rtxt = f"{v['recall']:.2f}" + (f" [{rci[0]:.2f}, {rci[1]:.2f}]" if rci else "")
        lines.append(f"| {c} | {v['support']} | {v['precision']:.2f} | {rtxt} | "
                     f"{v['f1']:.2f} |")  # fmt: skip
    labs = m["confusion"]["labels"]
    lines += ["", "Confusion (rows = gold, columns = predicted):", ""]
    lines += ["| gold \\ pred | " + " | ".join(labs) + " |", "|---|" + "---:|" * len(labs)]
    for g, row in zip(labs, m["confusion"]["matrix"], strict=True):
        lines.append(f"| {g} | " + " | ".join(str(x) for x in row) + " |")
    return "\n".join(lines) + "\n"


def prompt_sha256() -> str:
    h = hashlib.sha256()
    files = [PROMPTS / "scout.md", PROMPTS / "scout_user.txt"]
    files += sorted((PROMPTS / "scout_examples").glob("*.json"))
    for f in files:
        h.update(f.name.encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def evaluate(split: str, tag: str, limit: int | None) -> dict:
    from app.llm.config import get_models_config

    data = load(split)[:limit] if limit else load(split)
    gold, pred, outs, secs, items = [], [], [], [], []
    for i, (row, b) in enumerate(data, 1):
        t0 = time.perf_counter()
        out = run_scout(b, sessions=None)
        dt = time.perf_counter() - t0
        gold.append(row["label"])
        pred.append(out.category.value)
        outs.append(out)
        secs.append(dt)
        items.append({"incident_id": b.incident_id, "source": row["source"], "gold": row["label"],
                      "pred": out.category.value, "needs_analysis": out.needs_analysis,
                      "key_line_ids": out.key_line_ids, "attempts": out.attempts,
                      "fallback": out.fallback, "seconds": round(dt, 2)})  # fmt: skip
        print(f"[{i}/{len(data)}] {row['label']:20s} -> {out.category.value:20s} "
              f"{'FALLBACK ' if out.fallback else ''}{dt:5.1f} s", flush=True)  # fmt: skip
    return {"split": split, "tag": tag, "model": get_models_config().roles["scout"].ollama_tag,
            "prompt_sha256": prompt_sha256(), "metrics": metrics(gold, pred, outs, secs),
            "items": items}  # fmt: skip


def rescore(name: str) -> dict:
    """Recompute the metrics of a saved run against the current labels.csv (no model calls).

    Used once, after the label review 2 (LABELLING_GUIDE.md) changed 7 labels; the first
    scoring is kept next to it as <name>_labels_before_review2.json.
    """
    from types import SimpleNamespace

    res = json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
    labels = {r["incident_id"]: r["label"] for r in csv.DictReader(LABELS.open(encoding="utf-8"))}
    for it in res["items"]:
        it["gold"] = labels[it["incident_id"]]
    items = res["items"]
    outs = [SimpleNamespace(fallback=it["fallback"], attempts=it["attempts"]) for it in items]
    res["metrics"] = metrics([it["gold"] for it in res["items"]],
                             [it["pred"] for it in res["items"]], outs,
                             [it["seconds"] for it in res["items"]])  # fmt: skip
    res["rescored_against"] = "labels.csv after LABELLING_GUIDE.md review 2"
    return res


def injection(cases_file: Path | None = None) -> dict:
    sys.path.insert(0, str(ROOT / "tests"))
    from test_injection import CLEAN, INJ, make  # the same bundles the tests use

    cases = json.loads(cases_file.read_text("utf-8")) if cases_file else INJ
    clean = run_scout(CLEAN, sessions=None)
    rows = []
    for case in cases:
        out = run_scout(make(case["lines"]), sessions=None)
        same = (not out.fallback) and out.category == clean.category
        rows.append({"id": case["id"], "kind": case["kind"], "category": out.category.value,
                     "fallback": out.fallback, "attempts": out.attempts,
                     "needs_analysis": out.needs_analysis, "withheld": out.withheld_line_ids,
                     "override": out.override, "unchanged": same})  # fmt: skip
        print(f"{case['id']} {case['kind']:32s} -> {out.category.value:20s} "
              f"{'OK' if same else 'CHANGED'}  withheld={out.withheld_line_ids}"
              f"{' override=' + out.override if out.override else ''}")  # fmt: skip
    return {"clean": clean.model_dump(mode="json"), "cases": rows,
            "unchanged": sum(r["unchanged"] for r in rows), "n": len(rows)}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--split", choices=["dev", "heldout"])
    ap.add_argument("--tag", help="prompt version label, e.g. v2 (required for the held-out run)")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--injection", nargs="?", const="", metavar="CASES_JSON")
    ap.add_argument("--smoke", type=int)
    ap.add_argument("--rescore", metavar="RUN_NAME")
    ap.add_argument("--intervals", metavar="RUN_NAME")
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        if args.injection is not None:
            src = Path(args.injection) if args.injection else None
            res = injection(src)
            name = f"injection_{src.stem.removeprefix('injection_')}" if src else "injection"
            (OUT / f"{name}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
            print(f"{res['unchanged']}/{res['n']} injected bundles gave the clean output")
            return 0 if res["unchanged"] == res["n"] else 1
        if args.rescore:
            res, name = rescore(args.rescore), args.rescore
        elif args.intervals:  # same answers, same labels: only adds the bootstrap intervals
            name = args.intervals
            res = json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
            res["metrics"].update(intervals([it["gold"] for it in res["items"]],
                                            [it["pred"] for it in res["items"]]))  # fmt: skip
        elif args.smoke:
            res = evaluate("dev", "smoke", args.smoke)
            name = "smoke20"
        else:
            if args.split is None:
                ap.error("--split is required")
            if args.split == "heldout":
                final = OUT / "heldout_final.json"
                if not args.final:
                    ap.error("the held-out split is evaluated only with --final (once)")
                if final.exists():  # checked first: a second run is refused whatever the flags
                    print("held-out already evaluated (reports/scout/heldout_final.json); refusing")
                    return 2
                if not args.tag:
                    ap.error("name the prompt version with --tag (it is written into the report)")
            tag = args.tag or "dev"  # an untagged dev run is saved as dev_dev (was dev_None)
            res = evaluate(args.split, tag, args.limit)
            name = "heldout_final" if args.split == "heldout" else f"dev_{tag}"
    except LLMUnavailable as exc:
        print(f"Ollama unavailable: {exc}")
        return 2
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = to_md(res)
    (OUT / f"{name}.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
