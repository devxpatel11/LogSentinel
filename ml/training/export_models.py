"""Package the served models as versioned artefacts and register them (I2).

    python ml/training/export_models.py --dataset HDFS --version 1 [--register --activate]

* logreg: re-fitted with its frozen configuration (C, seed and threshold from
  reports/baselines/<DS>_best_configs.json; the fit is deterministic). The refit must reproduce the
  validation scores saved by the original run (max abs difference < 1e-9) or the export stops.
* lstm: the seed-0 weights from Week 7 (h, g, k from reports/lstm/<DS>_config.json); its validation
  scores are recomputed and compared with the saved ones the same way.

Each artefact is a folder ``models/registry/<name>/<version>/`` with ``model.bin`` (joblib or a
torch state_dict) and ``meta.json`` (kind, vocabulary as template TEXTS in column order, threshold,
data hash, metrics). Nothing here touches the test split. ``--register`` inserts a model_versions
row (path relative to MODEL_DIR, SHA-256 of model.bin); ``--activate`` makes it the active version.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

from app.ml.features import load_meta, load_split  # noqa: E402
from app.ml.serving import file_sha256  # noqa: E402

REGISTRY = ROOT / "models" / "registry"


def data_hash(features: Path, names: tuple[str, ...]) -> str:
    h = hashlib.sha256()
    for name in names:
        h.update((features / name).read_bytes())
    return h.hexdigest()


def library_versions() -> dict[str, str]:
    """Versions the artefact was saved with; the worker refuses a scikit-learn mismatch."""
    import sklearn
    import torch

    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "scikit-learn": sklearn.__version__,
        "torch": torch.__version__.split("+")[0],
    }


def vocabulary_texts(dataset: str) -> list[str]:
    proc = ROOT / "data" / "processed" / dataset
    vocab = load_meta(proc / "features")["vocabulary_template_ids"]
    texts = json.loads((proc / "templates.json").read_text(encoding="utf-8"))
    return [texts[str(t)] for t in vocab]


def export_logreg(dataset: str, out: Path) -> dict:
    import joblib
    from train_baselines import fit_and_score

    features = ROOT / "data" / "processed" / dataset / "features"
    best = json.loads((ROOT / "reports" / "baselines" / f"{dataset}_best_configs.json").read_text())
    cfg = best["logreg"]
    train, val = load_split(features, "train"), load_split(features, "val")
    normal = np.load(features / "train_normal_idx.npy")
    model, (s_val,) = fit_and_score("logreg", cfg["config"], cfg["seed"], train, normal, [val.x])
    with np.load(ROOT / "reports" / "baselines" / "scores" / f"{dataset}_logreg.npz") as z:
        diff = float(np.max(np.abs(z["val"] - s_val)))
    if diff > 1e-9:
        raise SystemExit(f"logreg refit does not reproduce the saved validation scores ({diff})")
    joblib.dump(model, out / "model.bin")
    results = json.loads((ROOT / "reports" / "baselines" / f"{dataset}_results.json").read_text())
    return {
        "kind": "logreg",
        "config": cfg["config"],
        "seed": cfg["seed"],
        "threshold": cfg["threshold"],
        "data_hash": data_hash(features, ("train_counts.npz",)),
        "metrics": {
            "val_f1": cfg["val_f1"],
            "val_pr_auc": cfg["val_pr_auc"],
            "test_f1": results["logreg"]["test"]["f1"],
        },  # fmt: skip
        "refit_val_max_abs_diff": diff,
    }


def export_lstm(dataset: str, out: Path, seed: int = 0) -> dict:
    import torch

    from app.ml.nn.lstm import NextTemplateLSTM, score_sessions, to_lstm_ids

    cfg = json.loads((ROOT / "reports" / "lstm" / f"{dataset}_config.json").read_text())
    weights = ROOT / Path(cfg["seeds"][str(seed)]["weights"].replace("\\", "/"))
    model = NextTemplateLSTM(cfg["vocab"], **cfg["arch"])
    model.load_state_dict(torch.load(weights, weights_only=True))
    model.eval()
    features = ROOT / "data" / "processed" / dataset / "features"
    val = load_split(features, "val")
    s_val = score_sessions(model, to_lstm_ids(val.events), val.offsets, cfg["h"]).worst_rank
    saved = ROOT / "reports" / "baselines" / "scores" / f"{dataset}_lstm_seed{seed}_val.npz"
    with np.load(saved) as z:
        diff = float(np.max(np.abs(z["scores"] - s_val)))
    if diff > 1e-9:
        raise SystemExit(f"lstm scores do not reproduce the saved validation scores ({diff})")
    shutil.copyfile(weights, out / "model.bin")
    res = json.loads((ROOT / "reports" / "lstm" / f"{dataset}_test_results.json").read_text())
    return {
        "kind": "lstm",
        "h": cfg["h"],
        "g": cfg["g"],
        "k": cfg["k"],
        "seed": seed,
        "arch": cfg["arch"],
        "lstm_vocab": cfg["vocab"],
        "threshold": float(cfg["g"] + 1),  # flag when the worst rank is above g (k = 1)
        "data_hash": data_hash(features, ("train_seq.npz",)),
        "metrics": {
            "val_f1": cfg["seeds"][str(seed)]["val_f1"],
            "test_f1": res["seeds"][str(seed)]["metrics"]["f1"],
        },  # fmt: skip
        "rescore_val_max_abs_diff": diff,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", default="HDFS")
    ap.add_argument("--version", type=int, default=1)
    ap.add_argument("--models", nargs="+", default=["logreg", "lstm"])
    ap.add_argument("--register", action="store_true")
    ap.add_argument("--activate", action="store_true")
    args = ap.parse_args(argv)
    vocab = vocabulary_texts(args.dataset)
    exported = []
    for name in args.models:
        out = REGISTRY / name / str(args.version)
        out.mkdir(parents=True, exist_ok=True)
        meta = (export_logreg if name == "logreg" else export_lstm)(args.dataset, out)
        meta |= {
            "name": name,
            "version": args.version,
            "dataset": args.dataset,
            "vocabulary": vocab,
            "libraries": library_versions(),
        }
        (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        sha = file_sha256(out / "model.bin")
        exported.append((name, out, sha, meta))
        print(f"{name} v{args.version}: {out.relative_to(ROOT)} sha256 {sha[:16]}... "
              f"threshold {meta['threshold']}")  # fmt: skip
    if args.register:
        from app.db.session import get_sessionmaker
        from app.ml.registry import register

        with get_sessionmaker()() as db:
            for name, out, sha, meta in exported:
                register(
                    db,
                    name=name,
                    version=args.version,
                    path=out.relative_to(REGISTRY).as_posix(),
                    artefact_sha256=sha,
                    data_hash=meta["data_hash"],
                    metrics=meta["metrics"],
                    activate=args.activate,
                )
            db.commit()
        print("registered" + (" and activated" if args.activate else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
