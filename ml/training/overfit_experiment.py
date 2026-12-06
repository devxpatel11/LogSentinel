"""Overfitting and regularisation experiment (F4). TRAIN and VALIDATION only; test is never read.

    python ml/training/overfit_experiment.py --dataset HDFS

1. Logistic regression: sweep C (inverse regularisation strength) on a log scale.
2. Random forest: sweep max_depth.
3. Learning curve: the chosen logistic regression trained on the first n% of the training period
   (chronological prefixes, so it is the "less history" question a deployment would face).
For every point: train and validation PR-AUC, plus validation F1 at the validation-best threshold.
Writes reports/baselines/<DS>_overfit.json and docs/figures/<DS>_validation_curves.png,
docs/figures/<DS>_learning_curve.png. Each point is one MLflow run (purpose=f4-sweep).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml" / "training"))

import numpy as np  # noqa: E402
import plotstyle  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from app.ml.evaluate import best_f1_threshold, evaluate  # noqa: E402
from app.ml.features import load_meta, load_split  # noqa: E402
from app.ml.tracking import log_run  # noqa: E402

C_GRID = [1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0]
DEPTHS = [1, 2, 3, 4, 6, 8, 12, 16, 24, None]
FRACTIONS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.7, 1.0]


def logreg(c: float):  # type: ignore[no-untyped-def]
    return make_pipeline(
        StandardScaler(with_mean=False),
        LogisticRegression(C=c, class_weight="balanced", max_iter=3000),
    )


def forest(depth: int | None, seed: int):  # type: ignore[no-untyped-def]
    return RandomForestClassifier(
        n_estimators=100, max_depth=depth, class_weight="balanced", n_jobs=-1, random_state=seed
    )


def point(model, xtr, ytr, val) -> dict:  # type: ignore[no-untyped-def]
    t0 = time.perf_counter()
    model.fit(xtr, ytr)
    s_tr, s_va = model.predict_proba(xtr)[:, 1], model.predict_proba(val.x)[:, 1]
    vm = evaluate(val.y, s_va, best_f1_threshold(val.y, s_va))
    return {
        "train_pr_auc": float(average_precision_score(ytr, s_tr)),
        "val_pr_auc": vm.pr_auc,
        "val_f1": vm.f1,
        "seconds": round(time.perf_counter() - t0, 1),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)
    features = ROOT / "data" / "processed" / args.dataset / "features"
    meta = {k: v for k, v in load_meta(features).items() if k != "vocabulary_template_ids"}
    train, val = load_split(features, "train"), load_split(features, "val")
    experiment = f"baselines-{args.dataset}"

    def run(name: str, params: dict, res: dict) -> None:
        log_run(
            experiment=experiment,
            run_name=f"f4-{name}",
            params={"dataset": args.dataset, "seed": args.seed, **params},
            val_metrics=res,
            data_meta=meta,
            tags={"purpose": "f4-sweep"},
        )
        print(
            f"{name:28s} train PR-AUC {res['train_pr_auc']:.4f}  val PR-AUC "
            f"{res['val_pr_auc']:.4f}  val F1 {res['val_f1']:.4f}",
            flush=True,
        )

    out: dict = {"C": [], "depth": [], "learning_curve": []}
    for c in C_GRID:
        r = point(logreg(c), train.x, train.y, val)
        out["C"].append({"C": c, **r})
        run(f"logreg-C={c:g}", {"model": "logreg", "C": c}, r)
    for d in DEPTHS:
        r = point(forest(d, args.seed), train.x, train.y, val)
        out["depth"].append({"max_depth": d, **r})
        run(f"rf-depth={d}", {"model": "random_forest", "max_depth": d, "n_estimators": 100}, r)

    best_c = max(out["C"], key=lambda p: p["val_pr_auc"])["C"]
    order = np.argsort(train.start, kind="stable")  # sessions are already time-ordered; be explicit
    for f in FRACTIONS:
        idx = order[: max(1, int(round(f * len(order))))]
        ytr = train.y[idx]
        if ytr.min() == ytr.max():  # need both classes to fit a classifier
            continue
        r = point(logreg(best_c), train.x[idx], ytr, val)
        out["learning_curve"].append(
            {"fraction": f, "sessions": int(len(idx)), "anomalies": int(ytr.sum()), **r}
        )
        run(f"logreg-C={best_c:g}-frac={f}", {"model": "logreg", "C": best_c, "fraction": f}, r)
    out["learning_curve_C"] = best_c

    rep = ROOT / "reports" / "baselines" / f"{args.dataset}_overfit.json"
    rep.write_text(json.dumps(out, indent=2), encoding="utf-8")
    plot(args.dataset, out)
    return 0


def plot(ds: str, out: dict) -> None:
    import matplotlib.pyplot as plt

    plotstyle.setup()
    figs = ROOT / "docs" / "figures"
    figs.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, key, xkey, title in (
        (axes[0], "C", "C", "Logistic regression: inverse regularisation C"),
        (axes[1], "depth", "max_depth", "Random forest: max_depth"),
    ):
        pts = out[key]
        xs = [p[xkey] for p in pts]
        if key == "depth":
            labels = ["None" if x is None else str(x) for x in xs]
            xs = list(range(len(xs)))
            ax.set_xticks(xs, labels)
        else:
            ax.set_xscale("log")
        tr, va = [p["train_pr_auc"] for p in pts], [p["val_pr_auc"] for p in pts]
        ax.plot(xs, tr, "-o", color=plotstyle.BLUE, label="train PR-AUC")
        ax.plot(xs, va, "-o", color=plotstyle.ORANGE, label="validation PR-AUC")
        i = int(np.argmax(va))
        ax.scatter([xs[i]], [va[i]], s=140, facecolors="none", edgecolors=plotstyle.TEXT, zorder=5)
        ax.annotate(
            f"val peak {va[i]:.3f}",
            (xs[i], va[i]),
            textcoords="offset points",
            xytext=(0, -18),
            ha="center",
            color=plotstyle.TEXT,
            fontsize=9,
        )
        ax.set_title(title)
        ax.set_xlabel(xkey)
        ax.set_ylabel("PR-AUC")
        ax.legend(loc="lower right")
    fig.suptitle(f"{ds}: training vs validation PR-AUC (test split not used)", fontsize=11)
    fig.savefig(figs / f"{ds}_validation_curves.png")
    plt.close(fig)

    lc = out["learning_curve"]
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    n = [p["sessions"] for p in lc]
    ax.plot(n, [p["train_pr_auc"] for p in lc], "-o", color=plotstyle.BLUE, label="train PR-AUC")
    ax.plot(
        n, [p["val_pr_auc"] for p in lc], "-o", color=plotstyle.ORANGE, label="validation PR-AUC"
    )
    ax.set_xscale("log")
    ax.set_xlabel("training sessions (earliest first)")
    ax.set_ylabel("PR-AUC")
    ax.set_title(f"{ds}: learning curve, logistic regression C={out['learning_curve_C']:g}")
    ax.legend(loc="lower right")
    fig.savefig(figs / f"{ds}_learning_curve.png")
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())
