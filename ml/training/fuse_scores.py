"""Choose a fusion rule on validation, then evaluate it on test ONCE (I1).

    python ml/training/fuse_scores.py --dataset HDFS            # validation only (any time)
    python ml/training/fuse_scores.py --dataset HDFS --final    # + the one test evaluation

Pairs (fixed before looking at any result): the LSTM (seed 0, the seed used to tune h, g, k) with
(1) logistic regression, the best supervised model, and (2) PCA, the best label-free model; the
second pair is the fully unsupervised option. For each pair the candidates are the OR rule, the
max rule and the weighted rule with w in {0.25, 0.5, 0.75}; thresholds of max/weighted are the
F1-maximising ones on validation. The winner per pair is the highest validation F1 (ties: higher
validation PR-AUC, then the simpler rule: or < max < weighted).

The normalisers (empirical CDFs) are fitted on the validation scores without labels; validation
labels choose the rule and its cut-off. Fusion is kept only if it beats the better single model on
validation; otherwise docs/FUSION.md says so and the single model is served.
Writes reports/fusion/<DS>_fusion.json and, with --final, scores in reports/baselines/scores/.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from app.ml.evaluate import best_f1_threshold, bootstrap_ci, evaluate  # noqa: E402
from app.ml.fusion import EmpiricalCdf, FusionRule, decide, fuse  # noqa: E402
from app.ml.tracking import final_done, log_run  # noqa: E402

SCORES = ROOT / "reports" / "baselines" / "scores"
OUT = ROOT / "reports" / "fusion"
PAIRS = (("logreg", "lstm_seed0"), ("pca", "lstm_seed0"))
SIMPLICITY = {"or": 0, "max": 1, "weighted": 2}


def load(dataset: str, model: str) -> dict:
    f = SCORES / f"{dataset}_{model}.npz"
    if f.exists():
        with np.load(f) as z:
            return {k: z[k] for k in ("val", "val_y", "test", "test_y")} | {
                "threshold": float(z["threshold"])
            }
    out: dict = {}
    for split in ("val", "test"):
        with np.load(SCORES / f"{dataset}_{model}_{split}.npz") as z:
            out[split], out[f"{split}_y"] = z["scores"], z["y"]
            out["threshold"] = float(z["threshold"])
    return out


def candidates(a: dict, b: dict) -> list[FusionRule]:
    base = {"threshold_a": a["threshold"], "threshold_b": b["threshold"]}
    rules = [FusionRule("or", **base), FusionRule("max", **base)]
    rules += [FusionRule("weighted", **base, weight=w) for w in (0.25, 0.5, 0.75)]
    return rules


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", default="HDFS")
    ap.add_argument("--final", action="store_true")
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict = {"dataset": args.dataset, "pairs": {}}
    for ma, mb in PAIRS:
        name = f"fusion_{ma}_lstm"
        a, b = load(args.dataset, ma), load(args.dataset, mb)
        y_val = a["val_y"]
        assert np.array_equal(y_val, b["val_y"]) and np.array_equal(a["test_y"], b["test_y"])
        ca, cb = EmpiricalCdf.fit(a["val"]), EmpiricalCdf.fit(b["val"])
        singles = {
            m: evaluate(y_val, d["val"], d["threshold"]).as_dict() for m, d in ((ma, a), (mb, b))
        }
        tried = []
        for rule in candidates(a, b):
            fused = fuse(rule, a["val"], b["val"], ca, cb)
            if rule.rule != "or":
                rule = FusionRule(
                    rule.rule, rule.threshold_a, rule.threshold_b, rule.weight,
                    best_f1_threshold(y_val, fused),
                )  # fmt: skip
            m = evaluate(y_val, fused, rule.cutoff)
            tried.append((rule, m))
            print(f"{name:20s} {rule.rule:8s} w={rule.weight:.2f} val F1 {m.f1:.4f} "
                  f"PR-AUC {m.pr_auc:.4f}", flush=True)  # fmt: skip
        rule, m = max(tried, key=lambda t: (t[1].f1, t[1].pr_auc, -SIMPLICITY[t[0].rule]))
        best_single = max(singles.values(), key=lambda d: d["f1"])
        entry = {
            "models": [ma, mb],
            "val_single": singles,
            "val_candidates": [
                {"rule": r.rule, "weight": r.weight, "cutoff": r.cutoff, **mm.as_dict()}
                for r, mm in tried
            ],
            "chosen": {
                "rule": rule.rule,
                "weight": rule.weight,
                "cutoff": rule.cutoff,
                "threshold_a": rule.threshold_a,
                "threshold_b": rule.threshold_b,
            },
            "val_chosen": m.as_dict(),
            "beats_best_single_on_val": bool(m.f1 > best_single["f1"]),
        }
        kept = entry["beats_best_single_on_val"]
        print(
            f"==> {name}: chosen {rule.rule} (w={rule.weight}) val F1 {m.f1:.4f}; "
            f"best single {best_single['f1']:.4f}; fusion kept: {kept}"
        )
        if args.final:
            if final_done(args.dataset, name):
                raise SystemExit(f"test set already used for {name} (see the ledger); refusing")
            s_val = fuse(rule, a["val"], b["val"], ca, cb)
            s_test = fuse(rule, a["test"], b["test"], ca, cb)
            y_test = a["test_y"]
            tm = evaluate(y_test, s_test, rule.cutoff)  # the ONE test evaluation of this rule
            assert np.array_equal(decide(rule, s_test), s_test >= rule.cutoff)
            ci = bootstrap_ci(y_test, s_test, rule.cutoff, n_boot=1000, seed=0)
            np.savez_compressed(SCORES / f"{args.dataset}_{name}.npz", val=s_val, val_y=y_val,
                                test=s_test, test_y=y_test, threshold=rule.cutoff)  # fmt: skip
            log_run(
                experiment=f"fusion-{args.dataset}",
                run_name=f"{name}-FINAL",
                params={"model": name, "dataset": args.dataset, **entry["chosen"]},
                val_metrics={"f1": m.f1, "pr_auc": m.pr_auc},
                data_meta={"pair": [ma, mb]},
                test_metrics={**tm.as_dict(), "f1_ci_low": ci["f1"][0], "f1_ci_high": ci["f1"][1]},
                final=True,
                tags={"purpose": "final"},
            )
            entry["test"] = {**tm.as_dict(), "f1_ci": ci["f1"], "pr_auc_ci": ci["pr_auc"]}
            print(f"    test F1 {tm.f1:.4f} [{ci['f1'][0]:.4f}, {ci['f1'][1]:.4f}] "
                  f"P {tm.precision:.4f} R {tm.recall:.4f} PR-AUC {tm.pr_auc:.4f}")  # fmt: skip
        report["pairs"][name] = entry
    suffix = "_final" if args.final else ""
    (OUT / f"{args.dataset}_fusion{suffix}.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
