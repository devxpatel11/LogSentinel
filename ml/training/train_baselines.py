"""Classical baselines on session count vectors (F1, F2, F3).

    python ml/training/train_baselines.py --dataset HDFS                 # tune + final (once)
    python ml/training/train_baselines.py --dataset HDFS --reproduce     # re-run best configs

Protocol (the same for every model, so the comparison is fair):
  1. every hyperparameter config is fitted on TRAIN and scored on VALIDATION only (one MLflow
     run each, validation metrics only);
  2. the config with the best validation PR-AUC is chosen; its threshold = F1-maximising
     threshold on validation;
  3. ONE final run per model refits the chosen config on train (same seed), scores TEST once with
     the frozen threshold, adds 1,000-sample bootstrap CIs and appends to the test ledger.
Supervised models (logistic regression, random forest) train on all train sessions with
class_weight="balanced"; unsupervised ones (PCA, Isolation Forest) train on NORMAL train sessions
only and score by reconstruction error / isolation.

--reproduce refits the frozen best configs from their seeds and checks test F1 within +-0.01 of the
ledger (tagged purpose=reproduction, so it does not count as another model selection).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from sklearn.decomposition import PCA  # noqa: E402
from sklearn.ensemble import IsolationForest, RandomForestClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from app.ml.evaluate import best_f1_threshold, bootstrap_ci, evaluate  # noqa: E402
from app.ml.features import load_meta, load_split  # noqa: E402
from app.ml.tracking import final_done, ledger_rows, log_run  # noqa: E402

OUT = ROOT / "reports" / "baselines"


class PCADetector:
    """Fit on normal sessions; score = squared reconstruction error (in standardised space)."""

    def __init__(self, variance: float, seed: int) -> None:
        self.scaler = StandardScaler()
        self.pca = PCA(n_components=variance, svd_solver="full", random_state=seed)

    def fit(self, x):  # type: ignore[no-untyped-def]
        z = self.scaler.fit_transform(x)
        self.pca.fit(z)
        return self

    def score(self, x) -> np.ndarray:  # type: ignore[no-untyped-def]
        z = self.scaler.transform(x)
        recon = self.pca.inverse_transform(self.pca.transform(z))
        return ((z - recon) ** 2).sum(axis=1)


GRIDS: dict[str, list[dict]] = {
    "logreg": [{"C": c} for c in (0.01, 0.1, 1.0, 10.0)],
    "random_forest": [{"n_estimators": n, "max_depth": d} for n in (100, 300) for d in (10, None)],
    "pca": [{"variance": v} for v in (0.9, 0.95, 0.99)],
    "isolation_forest": [
        {"n_estimators": n, "max_samples": m} for n in (100, 300) for m in (256, 4096)
    ],
}
SUPERVISED = {"logreg", "random_forest"}


def fit_and_score(model: str, cfg: dict, seed: int, train, normal_idx, xs: list):  # type: ignore[no-untyped-def]
    """Fit the model; return (fitted object, [scores for each matrix in xs])."""
    xtr = train.x
    if model == "logreg":
        m = make_pipeline(
            StandardScaler(with_mean=False),
            LogisticRegression(C=cfg["C"], class_weight="balanced", max_iter=2000),
        ).fit(xtr, train.y)
        return m, [m.predict_proba(x)[:, 1] for x in xs]
    if model == "random_forest":
        m = RandomForestClassifier(
            n_estimators=cfg["n_estimators"],
            max_depth=cfg["max_depth"],
            class_weight="balanced",
            n_jobs=-1,
            random_state=seed,
        ).fit(xtr, train.y)
        return m, [m.predict_proba(x)[:, 1] for x in xs]
    xn = xtr[normal_idx].toarray()
    if model == "pca":
        m = PCADetector(cfg["variance"], seed).fit(xn)
        return m, [m.score(x.toarray()) for x in xs]
    m = IsolationForest(
        n_estimators=cfg["n_estimators"],
        max_samples=min(cfg["max_samples"], len(xn)),
        random_state=seed,
        n_jobs=-1,
    ).fit(xn)
    return m, [-m.score_samples(x) for x in xs]  # higher = more anomalous


def data_hash(features: Path) -> str:
    h = hashlib.sha256()
    for name in ("train_counts.npz", "val_counts.npz", "test_counts.npz"):
        h.update((features / name).read_bytes())
    return h.hexdigest()[:16]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--models", nargs="*", default=list(GRIDS))
    ap.add_argument("--reproduce", action="store_true")
    args = ap.parse_args(argv)

    features = ROOT / "data" / "processed" / args.dataset / "features"
    meta = load_meta(features)
    meta_small = {k: v for k, v in meta.items() if k != "vocabulary_template_ids"}
    meta_small["data_hash"] = data_hash(features)
    train, val, test = (load_split(features, s) for s in ("train", "val", "test"))
    normal_idx = np.load(features / "train_normal_idx.npy")
    experiment = f"baselines-{args.dataset}"
    OUT.mkdir(parents=True, exist_ok=True)
    best_path = OUT / f"{args.dataset}_best_configs.json"

    if args.reproduce:
        best = json.loads(best_path.read_text(encoding="utf-8"))
        finals = {
            r["model"]: r["test_f1"]
            for r in ledger_rows()
            if r["purpose"] == "final" and r.get("dataset") == args.dataset
        }
        ok = True
        for model in args.models:
            b = best[model]
            _, (s_test,) = fit_and_score(model, b["config"], b["seed"], train, normal_idx, [test.x])
            m = evaluate(test.y, s_test, b["threshold"])
            diff = abs(m.f1 - finals[model])
            ok &= diff <= 0.01
            log_run(
                experiment=experiment,
                run_name=f"{model}-reproduction",
                params={"model": model, "dataset": args.dataset, "seed": b["seed"], **b["config"]},
                val_metrics={"f1": b["val_f1"], "pr_auc": b["val_pr_auc"]},
                data_meta=meta_small,
                test_metrics=m.as_dict(),
                final=True,
                tags={"purpose": "reproduction"},
            )
            print(f"{model:17s} test F1 {m.f1:.4f}  ledger {finals[model]:.4f}  diff {diff:.4f}")
        print("REPRODUCED" if ok else "NOT REPRODUCED (diff > 0.01)")
        return 0 if ok else 1

    used = [m for m in args.models if final_done(args.dataset, m)]
    if used:
        raise SystemExit(
            f"test set already used for {args.dataset} {used} (see the ledger); "
            "use --reproduce, or choose other --models"
        )
    results, best = {}, {}
    for model in args.models:
        tried = []
        for cfg in GRIDS[model]:
            t0 = time.perf_counter()
            _, (s_val,) = fit_and_score(model, cfg, args.seed, train, normal_idx, [val.x])
            thr = best_f1_threshold(val.y, s_val)
            vm = evaluate(val.y, s_val, thr)
            secs = time.perf_counter() - t0
            log_run(
                experiment=experiment,
                run_name=f"{model}-{json.dumps(cfg)}",
                params={
                    "model": model,
                    "dataset": args.dataset,
                    "seed": args.seed,
                    "cut_val": meta["cut_times"]["val_from"],
                    "cut_test": meta["cut_times"]["test_from"],
                    **cfg,
                },
                val_metrics={**vm.as_dict(), "fit_seconds": secs},
                data_meta=meta_small,
                tags={"purpose": "tuning"},
            )
            tried.append((vm.pr_auc, vm.f1, cfg, thr))
            print(
                f"{model:17s} {json.dumps(cfg):42s} val PR-AUC {vm.pr_auc:.4f} F1 {vm.f1:.4f}"
                f"  ({secs:.1f}s)",
                flush=True,
            )
        pr_auc, f1, cfg, thr = max(tried, key=lambda t: (t[0], t[1]))
        fitted, (s_val, s_test) = fit_and_score(
            model, cfg, args.seed, train, normal_idx, [val.x, test.x]
        )
        (OUT / "scores").mkdir(exist_ok=True)  # for the F2 score-distribution plot
        np.savez_compressed(
            OUT / "scores" / f"{args.dataset}_{model}.npz",
            val=s_val,
            val_y=val.y,
            test=s_test,
            test_y=test.y,
            threshold=thr,
        )
        tm = evaluate(test.y, s_test, thr)  # the ONE test evaluation of this model
        ci = bootstrap_ci(test.y, s_test, thr, n_boot=1000, seed=args.seed)
        log_run(
            experiment=experiment,
            run_name=f"{model}-FINAL",
            params={"model": model, "dataset": args.dataset, "seed": args.seed, **cfg},
            model=fitted,
            val_metrics={"f1": f1, "pr_auc": pr_auc, "threshold": thr},
            data_meta=meta_small,
            test_metrics={
                **tm.as_dict(),
                "f1_ci_low": ci["f1"][0],
                "f1_ci_high": ci["f1"][1],
                "pr_auc_ci_low": ci["pr_auc"][0],
                "pr_auc_ci_high": ci["pr_auc"][1],
            },
            final=True,
            tags={"purpose": "final"},
        )
        best[model] = {
            "config": cfg,
            "seed": args.seed,
            "threshold": thr,
            "val_f1": f1,
            "val_pr_auc": pr_auc,
        }
        results[model] = {
            "config": cfg,
            "val_pr_auc": pr_auc,
            "val_f1": f1,
            "test": tm.as_dict(),
            "ci": ci,
        }
        print(
            f"==> {model}: test F1 {tm.f1:.4f} [{ci['f1'][0]:.4f}, {ci['f1'][1]:.4f}] "
            f"PR-AUC {tm.pr_auc:.4f}",
            flush=True,
        )

        # saved after EVERY model: if a later model crashes, the finished one stays reproducible
        save_json(best_path, best)
        save_json(
            OUT / f"{args.dataset}_results.json",
            {**results, "_meta": {"random_guess_pr_auc": float(test.y.mean()), **meta_small}},
        )
    return 0


def save_json(path: Path, update: dict) -> None:
    """Merge `update` into the JSON object stored at `path` (created if missing)."""
    merged = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    merged.update(update)
    path.write_text(json.dumps(merged, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
