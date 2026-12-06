"""Why the LSTM's test F1 is far below its validation F1 (H4 diagnosis).

    python ml/training/lstm_gap_analysis.py --dataset HDFS

Re-reads the saved per-seed scores (reports/baselines/scores/<DS>_lstm_seed<k>_{val,test}.npz,
written by eval_detector.py) and slices the errors. Nothing is fitted, tuned or selected on the
test split; the "oracle" numbers are diagnostics that show how much of the gap a different g
would have closed, and they are never used as results. Writes reports/lstm/<DS>_gap_analysis.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from app.ml.evaluate import best_f1_threshold, evaluate  # noqa: E402
from app.ml.features import load_split  # noqa: E402

SCORES = ROOT / "reports" / "baselines" / "scores"


def keys_of(x) -> list[bytes]:  # type: ignore[no-untyped-def]
    return [r.tobytes() for r in x.toarray().astype(np.int32)]


def prf(y: np.ndarray, pred: np.ndarray) -> dict:
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {
        "sessions": int(len(y)),
        "anomalous": int(y.sum()),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": p,
        "recall": r,
        "f1": 2 * p * r / (p + r) if p + r else 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    args = ap.parse_args(argv)
    feats = ROOT / "data" / "processed" / args.dataset / "features"
    train = load_split(feats, "train")
    tr_keys = set(keys_of(train.x))
    out: dict = {"dataset": args.dataset}
    for name in ("val", "test"):
        split = load_split(feats, name)
        lengths = np.diff(split.offsets)
        seen = np.array([k in tr_keys for k in keys_of(split.x)])
        unk = np.asarray((split.x[:, 0] > 0).todense()).ravel()  # column 0 = UNK template
        res: dict = {
            "median_length_normal": float(np.median(lengths[split.y == 0])),
            "median_length_anomalous": float(np.median(lengths[split.y == 1])),
            "anomalous_with_unk_share": float(unk[split.y == 1].mean()),
            "normal_with_unk_share": float(unk[split.y == 0].mean()),
            "seeds": {},
        }
        for seed in (0, 1, 2):
            z = np.load(SCORES / f"{args.dataset}_lstm_seed{seed}_{name}.npz")
            s, y, thr = z["scores"], z["y"], float(z["threshold"])
            pred = s >= thr
            fn = ~pred & (y == 1)
            fp = pred & (y == 0)
            r = {
                "all": prf(y, pred),
                "seen_in_train": prf(y[seen], pred[seen]),
                "novel": prf(y[~seen], pred[~seen]),
                "fn_median_length": float(np.median(lengths[fn])) if fn.any() else None,
                "fn_with_unk_share": float(unk[fn].mean()) if fn.any() else None,
                "fn_short_le_3_share": float((lengths[fn] <= 3).mean()) if fn.any() else None,
                "fp_median_length": float(np.median(lengths[fp])) if fp.any() else None,
                "fp_seen_in_train_share": float(seen[fp].mean()) if fp.any() else None,
                "fn_worst_rank_counts": {
                    str(int(v)): int(c)
                    for v, c in zip(*np.unique(s[fn].astype(int), return_counts=True), strict=True)
                },
            }
            if name == "test":  # diagnostic only: best possible threshold on test itself
                r["oracle_test_threshold"] = float(best_f1_threshold(y, s))
                r["oracle_test_threshold_f1"] = evaluate(y, s, r["oracle_test_threshold"]).f1
            res["seeds"][str(seed)] = r
        out[name] = res
    path = ROOT / "reports" / "lstm" / f"{args.dataset}_gap_analysis.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
