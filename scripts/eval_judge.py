"""Run the JUDGE seeded-fabrication benchmark (M3), once per configuration.

    python scripts/eval_judge.py --final                     # JUDGE as configured (gemma3:4b)
    python scripts/eval_judge.py --final --same-family       # JUDGE on qwen3:4b (same family)

Each of the 60 items in benchmark/judge/items.jsonl (built by build_judge_benchmark.py; its
sha256 is checked first) is judged exactly once at temperature 0 through the production code
path (app.llm.judge.judge_claim: same prompt, same schema, at most 2 retries on invalid JSON).
No item is re-run and no prompt is changed after seeing results: an existing result file makes
the script refuse (exit 2). keep_alive is raised to 10m for the run only so that the model is
not reloaded 60 times; it does not change any answer.

Metrics (predeclared in benchmark/judge/README.md):
* detection rate   corrupted items whose verdict is not ``supported`` (n = 30), target >= 70%
* false-reject     true items judged ``unsupported`` (would be dropped), n = 30
* strict accept    true items judged ``supported`` (not merely partial)
* per type         detection and exact-label agreement for each corruption type (n = 6 each)
* fallbacks        items with no valid verdict after retries (counted as ``unsupported``,
  exactly as the pipeline does)
All rates carry 95% Wilson intervals. Writes reports/judge/<name>.json and .md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_scout import wilson  # noqa: E402

from app.llm.client import call  # noqa: E402
from app.llm.judge import JudgeStats, judge_claim  # noqa: E402

DIR = ROOT / "benchmark" / "judge"
OUT = ROOT / "reports" / "judge"
SAME_FAMILY = {
    "model": "ollama_chat/qwen3:4b",
    "think": False,
    "chars_per_token": 1.53,
}
TARGET_DETECTION = 0.70
MAX_FALSE_REJECT = 0.20


def rate(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None,
            "wilson95": [round(lo, 4), round(hi, 4)]}  # fmt: skip


def load_items() -> list[dict]:
    raw = (DIR / "items.jsonl").read_bytes()
    want = (DIR / "items.sha256").read_text(encoding="utf-8").split()[0]
    got = hashlib.sha256(raw).hexdigest()
    if got != want:
        raise SystemExit(
            f"items.jsonl changed since it was built (sha256 {got[:12]} != {want[:12]})"
        )
    return [json.loads(line) for line in raw.decode("utf-8").splitlines()]


def score(rows: list[dict]) -> dict:
    true = [r for r in rows if r["kind"] == "true"]
    bad = [r for r in rows if r["kind"] != "true"]
    by_type: dict[str, list[dict]] = defaultdict(list)
    for r in bad:
        by_type[r["kind"]].append(r)
    detection = rate(sum(r["verdict"] != "supported" for r in bad), len(bad))
    false_reject = rate(sum(r["verdict"] == "unsupported" for r in true), len(true))
    return {
        "n_items": len(rows),
        "detection": detection,
        "false_reject": false_reject,
        "true_strict_supported": rate(sum(r["verdict"] == "supported" for r in true), len(true)),
        "true_partial": rate(sum(r["verdict"] == "partial" for r in true), len(true)),
        "exact_label": rate(sum(r["verdict"] == r["expected"] for r in rows), len(rows)),
        "per_type": {
            k: {
                "expected": v[0]["expected"],
                "detection": rate(sum(r["verdict"] != "supported" for r in v), len(v)),
                "exact_label": rate(sum(r["verdict"] == r["expected"] for r in v), len(v)),
                "verdicts": {
                    x: sum(r["verdict"] == x for r in v)
                    for x in ("supported", "partial", "unsupported")
                },  # fmt: skip
            }
            for k, v in sorted(by_type.items())
        },
        "fallbacks": sum(r["fallback"] for r in rows),
        "invalid_attempts": sum(r["attempts"] - 1 for r in rows),
        "median_s": round(statistics.median(r["seconds"] for r in rows), 1),
        "meets_detection_target": detection["rate"] >= TARGET_DETECTION,
        "within_false_reject_limit": false_reject["rate"] <= MAX_FALSE_REJECT,
    }


def to_md(res: dict) -> str:
    m = res["metrics"]

    def f(x: dict) -> str:
        return (
            f"{x['k']}/{x['n']} = {x['rate']:.2f} [{x['wilson95'][0]:.2f}, {x['wilson95'][1]:.2f}]"
        )

    out = [
        f"# JUDGE fabrication benchmark — {res['name']}",
        "",
        f"Model: `{res['model']}`; items sha256 `{res['items_sha256'][:16]}`; run {res['run_at']}.",
        "Each item judged once at temperature 0; 95% Wilson intervals.",
        "",
        "| metric | value |",
        "|---|---|",
        f"| detection on corrupted items (target >= {TARGET_DETECTION:.0%}) "
        f"| {f(m['detection'])} |",
        f"| false-reject on true items (unsupported; limit <= {MAX_FALSE_REJECT:.0%}) "
        f"| {f(m['false_reject'])} |",
        f"| true items judged fully supported | {f(m['true_strict_supported'])} |",
        f"| true items judged partial | {f(m['true_partial'])} |",
        f"| exact label agreement (all 60) | {f(m['exact_label'])} |",
        f"| fallbacks (no valid verdict) | {m['fallbacks']} |",
        f"| invalid attempts retried | {m['invalid_attempts']} |",
        f"| median seconds per item | {m['median_s']} |",
        "",
        "| corruption type | expected | detected (not supported) | exact label | S / P / U |",
        "|---|---|---|---|---|",
    ]  # fmt: skip
    for k, v in m["per_type"].items():
        vv = v["verdicts"]
        out.append(f"| {k} | {v['expected']} | {f(v['detection'])} | {f(v['exact_label'])} | "
                   f"{vv['supported']} / {vv['partial']} / {vv['unsupported']} |")  # fmt: skip
    out += [
        "",
        "## Every item",
        "",
        "| item | kind | expected | verdict | reason |",
        "|---|---|---|---|---|",
    ]
    for r in res["rows"]:
        reason = r["reason"].replace("|", "/").replace("\n", " ")
        out.append(
            f"| {r['item_id']} | {r['kind']} | {r['expected']} | {r['verdict']} | {reason} |"
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--final", action="store_true", help="required: the one recorded run")
    ap.add_argument("--same-family", action="store_true", help="JUDGE on qwen3:4b instead")
    args = ap.parse_args(argv)
    if not args.final:
        ap.error("--final is required (the benchmark is run once per configuration)")
    name = "final_same_family" if args.same_family else "final"
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / f"{name}.json").exists():
        print(f"reports/judge/{name}.json exists: the benchmark is run once. Refusing.")
        return 2
    items = load_items()
    overrides = {"keep_alive": "10m"} | (SAME_FAMILY if args.same_family else {})
    from app.llm.config import get_models_config

    model = overrides.get("model") or get_models_config().roles["judge"].model
    rows = []
    for i, it in enumerate(items, 1):
        stats = JudgeStats()
        t0 = time.perf_counter()
        reply, attempts = judge_claim(it["cause"], it["lines"], call, stats,
                                      sessions=None, overrides=overrides)  # fmt: skip
        secs = time.perf_counter() - t0
        verdict = reply.verdict.value if reply else "unsupported"
        row = {
            "item_id": it["item_id"], "kind": it["kind"], "expected": it["expected"],
            "verdict": verdict, "reason": reply.reason if reply else "no valid verdict (fallback)",
            "fallback": reply is None, "attempts": attempts, "seconds": round(secs, 1),
        }  # fmt: skip
        rows.append(row)
        print(f"[{i}/{len(items)}] {it['item_id']} {it['kind']:<15} expected={it['expected']:<11} "
              f"got={verdict:<11} {secs:.1f} s", flush=True)  # fmt: skip
    res = {
        "name": name,
        "model": model,
        "items_sha256": hashlib.sha256((DIR / "items.jsonl").read_bytes()).hexdigest(),
        "run_at": time.strftime("%Y-%m-%d %H:%M"),
        "metrics": score(rows),
        "rows": rows,
    }
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    (OUT / f"{name}.md").write_text(to_md(res), encoding="utf-8")
    m = res["metrics"]
    print(
        f"detection {m['detection']['rate']:.2f} {m['detection']['wilson95']}; "
        f"false-reject {m['false_reject']['rate']:.2f} {m['false_reject']['wilson95']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
