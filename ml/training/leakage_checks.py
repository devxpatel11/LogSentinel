"""Evidence that the near-perfect HDFS baseline scores are not leakage (F-CHECK).

    python ml/training/leakage_checks.py --dataset HDFS

The F-CHECK asks to flag any metric near 1.0 as a possible leakage signal and to show the evidence
that rules it out. Four checks; none of them fits or tunes anything on the TEST split:

1. Label permutation: logistic regression trained on SHUFFLED training labels must fall to the
   random-guess PR-AUC on validation. If it does not, the features encode the label by
   construction (for example through a leaked column).
2. Single-template rule: the best rule "template t occurs in the session" (chosen on train) is
   scored on validation. A high score means the task is easy because a few templates only occur
   in failures, a property of the data, not a leak.
3. Exact duplicates: the share of validation/test count vectors that also occur in train, and
   the saved FINAL scores (reports/baselines/scores/, from the one test evaluation) re-sliced into
   "seen in train" and "novel" sessions. A model that only memorised would fail on novel ones.
   This re-reads saved scores; it is not a second test evaluation and selects nothing. The
   novel-session F1 carries the same 1,000-sample bootstrap interval as the headline F1.
4. Top random-forest features with the template text, for the analysis in docs/BASELINES.md.
Writes reports/baselines/<DS>_leakage_checks.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from app.ml.evaluate import best_f1_threshold, bootstrap_ci, evaluate  # noqa: E402
from app.ml.features import load_meta, load_split  # noqa: E402

OUT = ROOT / "reports" / "baselines"


def row_keys(x) -> list[bytes]:  # type: ignore[no-untyped-def]
    """One hashable key per row of a sparse count matrix (exact duplicate detection)."""
    dense = x.toarray().astype(np.int32)
    return [r.tobytes() for r in dense]


def f1_at(y: np.ndarray, s: np.ndarray, thr: float) -> dict:
    if y.sum() == 0:
        return {"sessions": int(len(y)), "anomalous": 0}
    m = evaluate(y, s, thr)
    return {
        "sessions": int(len(y)),
        "anomalous": int(y.sum()),
        "precision": m.precision,
        "recall": m.recall,
        "f1": m.f1,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)
    proc = ROOT / "data" / "processed" / args.dataset
    feats = proc / "features"
    meta = load_meta(feats)
    train, val, test = (load_split(feats, s) for s in ("train", "val", "test"))
    rng = np.random.default_rng(args.seed)
    out: dict = {"dataset": args.dataset}

    # 1. label permutation (validation only), 5 shuffles; plus random projections as a control:
    #    if random weights rank anomalies high too, the signal is the geometry of the count
    #    vectors (anomalies are outliers), not label information.
    perm, proj = [], []
    scaler = StandardScaler(with_mean=False).fit(train.x)
    zva = scaler.transform(val.x)
    for _ in range(5):
        lr = make_pipeline(
            StandardScaler(with_mean=False),
            LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000),
        ).fit(train.x, rng.permutation(train.y))
        perm.append(float(average_precision_score(val.y, lr.predict_proba(val.x)[:, 1])))
        w = rng.standard_normal(zva.shape[1])
        proj.append(float(average_precision_score(val.y, np.abs(zva @ w))))
    out["permutation"] = {
        "val_pr_auc_shuffled_labels": perm,
        "val_pr_auc_abs_random_projection": proj,
        "val_random_guess_pr_auc": float(val.y.mean()),
    }

    # 2. best single-template rule (chosen on train, scored on validation)
    present_tr = (train.x > 0).toarray()
    present_va = (val.x > 0).toarray()
    best = None
    for j in range(present_tr.shape[1]):
        m = evaluate(train.y, present_tr[:, j].astype(float), 0.5)
        if best is None or m.f1 > best[1]:
            best = (j, m.f1)
    j = best[0]
    vm = evaluate(val.y, present_va[:, j].astype(float), 0.5)
    vocab = meta["vocabulary_template_ids"]
    texts = json.loads((proc / "templates.json").read_text(encoding="utf-8"))

    def text_of(col: int) -> str:
        return "UNK" if col == 0 else texts.get(str(vocab[col - 1]), "?")

    out["single_template_rule"] = {
        "column": int(j),
        "template": text_of(j),
        "train_f1": best[1],
        "val_precision": vm.precision,
        "val_recall": vm.recall,
        "val_f1": vm.f1,
    }
    # any-of rule: templates that never occur in a normal TRAIN session
    normal_tr = present_tr[train.y == 0].any(axis=0)
    only_anom = [c for c in range(present_tr.shape[1]) if present_tr[train.y == 1, c].any()]
    only_anom = [c for c in only_anom if not normal_tr[c]]
    rule = present_va[:, only_anom].any(axis=1).astype(float) if only_anom else np.zeros(len(val.y))
    rm = evaluate(val.y, rule, 0.5)
    out["anomaly_only_templates_rule"] = {
        "templates": [text_of(c) for c in only_anom],
        "val_precision": rm.precision,
        "val_recall": rm.recall,
        "val_f1": rm.f1,
    }

    # 3. exact duplicates and novel-session performance from the saved final scores
    tr_keys = set(row_keys(train.x))
    dup: dict = {"distinct_train_vectors": len(tr_keys)}
    for name, split in (("val", val), ("test", test)):
        seen = np.array([k in tr_keys for k in row_keys(split.x)])
        dup[name] = {
            "sessions": int(len(seen)),
            "seen_in_train_share": float(seen.mean()),
            "anomalous_seen_in_train_share": float(seen[split.y == 1].mean()),
        }
        for model in ("logreg", "random_forest"):
            f = OUT / "scores" / f"{args.dataset}_{model}.npz"
            if not f.exists():
                continue
            z = np.load(f)
            s, thr = z[name], float(z["threshold"])
            dup[name][model] = {
                "seen": f1_at(split.y[seen], s[seen], thr),
                "novel": f1_at(split.y[~seen], s[~seen], thr),
            }
            if (split.y[~seen] == 1).any():  # Week 16 CRITIC: the novel F1 needs an interval
                ci = bootstrap_ci(split.y[~seen], s[~seen], thr)  # same 1,000-sample bootstrap
                dup[name][model]["novel"]["f1_ci95"] = list(ci["f1"])
            if name == "test":  # what threshold WOULD have been best on test (diagnostic only)
                dup[name][model]["oracle_test_threshold_f1"] = evaluate(
                    split.y, s, best_f1_threshold(split.y, s)
                ).f1
    out["duplicates"] = dup

    # 4. random-forest feature importances (train only)
    rf = RandomForestClassifier(
        n_estimators=100, class_weight="balanced", n_jobs=-1, random_state=args.seed
    ).fit(train.x, train.y)
    order = np.argsort(rf.feature_importances_)[::-1][:8]
    out["rf_top_features"] = [
        {"column": int(c), "importance": float(rf.feature_importances_[c]), "template": text_of(c)}
        for c in order
    ]

    path = OUT / f"{args.dataset}_leakage_checks.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
