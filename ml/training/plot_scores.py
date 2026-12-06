"""Score distributions, normal vs anomalous sessions (F2).

    python ml/training/plot_scores.py --dataset HDFS

Uses the scores saved by the ONE final run of train_baselines.py (reports/baselines/scores/), so
no model is refitted and the test set is not scored again. One panel per model: density
histograms of the test-split anomaly score for normal and anomalous sessions (each class scaled to
area 1, because anomalies are rare) with the frozen validation threshold. Also prints the share
of each class on the wrong side of the threshold, the numbers behind the two-sentence overlap
description in docs/BASELINES.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "training"))

import numpy as np  # noqa: E402
import plotstyle  # noqa: E402

MODELS = [
    ("pca", "PCA reconstruction error", True),
    ("isolation_forest", "Isolation Forest", False),
    ("logreg", "Logistic regression", False),
    ("random_forest", "Random forest", False),
]


def main(argv: list[str] | None = None) -> int:
    import matplotlib.pyplot as plt

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    args = ap.parse_args(argv)
    src = ROOT / "reports" / "baselines" / "scores"
    plotstyle.setup()
    fig, axes = plt.subplots(2, 2, figsize=(11, 7))
    summary = {}
    for ax, (name, title, log) in zip(axes.ravel(), MODELS, strict=True):
        path = src / f"{args.dataset}_{name}.npz"
        if not path.exists():
            ax.set_visible(False)
            continue
        z = np.load(path)
        s, y, thr = z["test"].astype(float), z["test_y"].astype(bool), float(z["threshold"])
        if log:  # reconstruction error spans orders of magnitude
            s, thr = np.log10(s + 1e-6), np.log10(thr + 1e-6)
        bins = np.linspace(s.min(), s.max(), 60)
        ax.hist(
            s[~y],
            bins=bins,
            density=True,
            color=plotstyle.BLUE,
            alpha=0.55,
            label=f"normal (n={int((~y).sum()):,})",
        )
        ax.hist(
            s[y],
            bins=bins,
            density=True,
            color=plotstyle.ORANGE,
            alpha=0.55,
            label=f"anomalous (n={int(y.sum()):,})",
        )
        ax.axvline(
            thr, color=plotstyle.TEXT, linewidth=1.2, linestyle="--", label="threshold (validation)"
        )
        ax.set_yscale("log")
        ax.set_title(title)
        ax.set_xlabel("log10(score)" if log else "score")
        ax.set_ylabel("density (log scale)")
        pred = s >= thr
        summary[name] = {
            "normal_above_threshold": float(pred[~y].mean()),
            "anomalous_below_threshold": float((~pred[y]).mean()),
            "median_normal": float(np.median(s[~y])),
            "median_anomalous": float(np.median(s[y])),
        }
    fig.suptitle(
        f"{args.dataset} test split: anomaly-score distributions by true label", fontsize=11
    )
    handles, labels = axes.ravel()[0].get_legend_handles_labels()  # one shared legend
    fig.legend(handles, labels, loc="upper center", ncol=3, fontsize=9, bbox_to_anchor=(0.5, 0.95))
    fig.tight_layout(rect=(0, 0, 1, 0.9), h_pad=2.0)
    out = ROOT / "docs" / "figures" / f"{args.dataset}_score_distributions.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    print(out)
    print(json.dumps(summary, indent=2))
    (ROOT / "reports" / "baselines" / f"{args.dataset}_score_overlap.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
