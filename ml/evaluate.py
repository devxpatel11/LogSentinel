"""One evaluation harness for every final model (I0) and the ledger check (Week 5+).

    python ml/evaluate.py --check-only          # assert: each final model used the test set once
    python ml/evaluate.py --final               # the frozen "Week 8 final" comparison

``--final`` does NOT run any model on the test split again. Every model's single final evaluation
saved its test scores (``reports/baselines/scores/``); the harness re-reads those frozen scores and
computes every metric with the SAME code, so the table cannot mix metric implementations:

* precision, recall, F1 at the validation-chosen threshold, PR-AUC, and 95% bootstrap intervals
  (1,000 resamples of test sessions) for F1 and PR-AUC, plus the random-guess PR-AUC;
* a time-split view: the same metrics on the first and second half of the test period (by session
  start time), to expose drift;
* paired bootstrap of the F1 difference for chosen model pairs (same resampled sessions for both
  models): a 95% interval containing 0 means the comparison is statistically unconvincing;
* a consistency check: every recomputed F1 must equal the F1 recorded in the test ledger.

Writes reports/eval/<DS>_final.json and .md and replaces the "Week 8 final" block in
docs/BASELINES.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from app.ml.evaluate import bootstrap_ci, evaluate  # noqa: E402
from app.ml.tracking import LEDGER, check_ledger, ledger_rows  # noqa: E402

SCORES = ROOT / "reports" / "baselines" / "scores"
OUT = ROOT / "reports" / "eval"
BEGIN, END = "<!-- WEEK8-FINAL:BEGIN -->", "<!-- WEEK8-FINAL:END -->"

LABELS = {
    "logreg": ("Logistic regression", "supervised, counts"),
    "random_forest": ("Random forest", "supervised, counts"),
    "pca": ("PCA reconstruction", "unsupervised, counts"),
    "isolation_forest": ("Isolation Forest", "unsupervised, counts"),
    "mlp_seed0": ("MLP seed 0", "supervised, counts"),
    "mlp_seed1": ("MLP seed 1", "supervised, counts"),
    "mlp_seed2": ("MLP seed 2", "supervised, counts"),
    "lstm_seed0": ("LSTM seed 0", "unsupervised, sequence"),
    "lstm_seed1": ("LSTM seed 1", "unsupervised, sequence"),
    "lstm_seed2": ("LSTM seed 2", "unsupervised, sequence"),
    "fusion_logreg_lstm": ("Fusion LR + LSTM", "fusion (I1)"),
    "fusion_pca_lstm": ("Fusion PCA + LSTM", "fusion (I1)"),
}
PAIRS = [
    ("logreg", "mlp_seed0"),
    ("logreg", "random_forest"),
    ("pca", "lstm_seed0"),
    ("fusion_pca_lstm", "pca"),
    ("fusion_logreg_lstm", "logreg"),
]


def load_scores(dataset: str, model: str) -> tuple[np.ndarray, np.ndarray, float]:
    """(test scores, test labels, frozen threshold) saved by the model's final evaluation."""
    f = SCORES / f"{dataset}_{model}.npz"
    if f.exists():  # baselines, MLP, fusion: one file with val/test arrays
        with np.load(f) as z:
            return z["test"], z["test_y"], float(z["threshold"])
    with np.load(SCORES / f"{dataset}_{model}_test.npz") as z:  # LSTM: one file per split
        return z["scores"], z["y"], float(z["threshold"])


def metrics_block(y: np.ndarray, s: np.ndarray, thr: float, seed: int) -> dict:
    m = evaluate(y, s, thr)
    ci = bootstrap_ci(y, s, thr, n_boot=1000, seed=seed)
    return {
        **m.as_dict(),
        "f1_ci": ci["f1"],
        "pr_auc_ci": ci["pr_auc"],
        "random_pr_auc": float(y.mean()),
    }


def paired_f1_diff(y, pa, pb, n_boot=1000, seed=0) -> dict:  # type: ignore[no-untyped-def]
    """F1(a) - F1(b) on the same bootstrap resamples; 95% percentile interval."""
    rng = np.random.default_rng(seed)

    def f1(yy, pp):  # type: ignore[no-untyped-def]
        tp = np.count_nonzero(pp & (yy == 1))
        fp = np.count_nonzero(pp & (yy == 0))
        fn = np.count_nonzero(~pp & (yy == 1))
        return 2 * tp / (2 * tp + fp + fn) if tp else 0.0

    diffs = np.empty(n_boot)
    for b in range(n_boot):
        idx = rng.integers(0, len(y), size=len(y))
        diffs[b] = f1(y[idx], pa[idx]) - f1(y[idx], pb[idx])
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {
        "diff": f1(y, pa) - f1(y, pb),
        "ci": [float(lo), float(hi)],
        "convincing": bool(lo > 0 or hi < 0),
    }


def fmt_ci(ci) -> str:  # type: ignore[no-untyped-def]
    return f"[{ci[0]:.3f}, {ci[1]:.3f}]"


def to_markdown(res: dict) -> str:
    t = res["test"]
    lines = [
        f"Test split: {t['sessions']:,} sessions ({t['anomalous']:,} anomalous); random-guess "
        f"PR-AUC {t['random_pr_auc']:.4f}. Test period split at {res['half_cut']} into a first "
        f"half ({res['halves']['first']['sessions']:,} sessions, "
        f"{res['halves']['first']['anomalous']} anomalous) and a second half "
        f"({res['halves']['second']['sessions']:,} sessions, "
        f"{res['halves']['second']['anomalous']} anomalous).",
        "",
        "| Model | Type | Precision | Recall | F1 [95% CI] | PR-AUC [95% CI] | F1 1st half | "
        "F1 2nd half | TP / FP / FN |",
        "|---|---|---:|---:|---|---|---:|---:|---|",
    ]
    for name, r in res["models"].items():
        a, h1, h2 = r["all"], r["first_half"], r["second_half"]
        lines.append(
            f"| {LABELS.get(name, (name, ''))[0]} | {LABELS.get(name, ('', '-'))[1]} | "
            f"{a['precision']:.3f} | {a['recall']:.3f} | **{a['f1']:.3f}** {fmt_ci(a['f1_ci'])} | "
            f"{a['pr_auc']:.3f} {fmt_ci(a['pr_auc_ci'])} | {h1['f1']:.3f} | {h2['f1']:.3f} | "
            f"{int(a['tp'])} / {int(a['fp'])} / {int(a['fn'])} |"
        )
    lines += [
        "",
        "Paired bootstrap of the F1 difference (same 1,000 resamples for both models):",
        "",
        "| Comparison | F1 difference | 95% CI | Statistically convincing? |",
        "|---|---:|---|---|",
    ]
    for p in res["pairs"]:
        lines.append(
            f"| {LABELS[p['a']][0]} - {LABELS[p['b']][0]} | {p['diff']:+.4f} | "
            f"[{p['ci'][0]:+.4f}, {p['ci'][1]:+.4f}] | "
            f"{'yes' if p['convincing'] else 'no (interval contains 0)'} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--check-only", action="store_true", help="only verify the test ledger")
    ap.add_argument("--final", action="store_true", help="build the frozen Week 8 comparison")
    ap.add_argument("--dataset", default="HDFS")
    args = ap.parse_args(argv)
    if not LEDGER.exists():
        print("no test ledger yet (no final model evaluated)")
        return 0
    finals = check_ledger()
    repro = sum(r["purpose"] == "reproduction" for r in ledger_rows())
    print(
        f"test ledger OK: {len(finals)} final models, each evaluated once; "
        f"{repro} reproduction runs"
    )
    if not args.final:
        return 0

    sys.path.insert(0, str(ROOT))
    from app.ml.features import load_split

    test = load_split(ROOT / "data" / "processed" / args.dataset / "features", "test")
    start = test.start.astype(np.int64)
    mid = int(start.min() + (start.max() - start.min()) // 2)
    first = start < mid
    ledger_f1 = {
        r["model"]: r["test_f1"]
        for r in ledger_rows()
        if r["purpose"] == "final" and r.get("dataset") == args.dataset
    }
    models = [m for m in LABELS if m in ledger_f1]
    res: dict = {"dataset": args.dataset, "models": {}, "pairs": []}
    preds: dict[str, np.ndarray] = {}
    for i, name in enumerate(models):
        s, y, thr = load_scores(args.dataset, name)
        assert np.array_equal(y, test.y), f"{name}: saved labels are not the test split in order"
        block = metrics_block(y, s, thr, seed=i)
        if abs(block["f1"] - ledger_f1[name]) > 1e-9:
            raise SystemExit(f"{name}: recomputed F1 {block['f1']} != ledger {ledger_f1[name]}")
        res["models"][name] = {
            "threshold": thr,
            "all": block,
            "first_half": metrics_block(y[first], s[first], thr, seed=i),
            "second_half": metrics_block(y[~first], s[~first], thr, seed=i),
        }
        preds[name] = s >= thr
        print(f"{name:20s} F1 {block['f1']:.4f} {fmt_ci(block['f1_ci'])}", flush=True)
    for a, b in PAIRS:
        if a in preds and b in preds:
            res["pairs"].append({"a": a, "b": b, **paired_f1_diff(test.y, preds[a], preds[b])})
    from datetime import UTC, datetime

    res["half_cut"] = datetime.fromtimestamp(mid, UTC).isoformat()
    res["test"] = {
        "sessions": int(len(test.y)),
        "anomalous": int(test.y.sum()),
        "random_pr_auc": float(test.y.mean()),
    }
    res["halves"] = {
        "first": {"sessions": int(first.sum()), "anomalous": int(test.y[first].sum())},
        "second": {"sessions": int((~first).sum()), "anomalous": int(test.y[~first].sum())},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{args.dataset}_final.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = to_markdown(res)
    (OUT / f"{args.dataset}_final.md").write_text(md, encoding="utf-8")
    doc = ROOT / "docs" / "BASELINES.md"
    text = doc.read_text(encoding="utf-8")
    if BEGIN in text:
        a, rest = text.split(BEGIN, 1)
        text = a + BEGIN + "\n" + md + END + rest.split(END, 1)[1]
        doc.write_text(text, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
