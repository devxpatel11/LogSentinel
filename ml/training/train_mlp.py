"""MLP on session count vectors (G3), compared fairly with the Week 5 baselines.

    python ml/training/train_mlp.py --dataset HDFS --seeds 0 1 2
    python ml/training/train_mlp.py --dataset HDFS --reproduce   # P3: frozen config, +-0.01 check

Same protocol as train_baselines.py: features log1p(count) (no fitted scaler, so nothing leaks from
validation/test); a 4-config tuning budget (hidden size x learning rate, like the 4 configs per
baseline) on seed 0 judged by validation PR-AUC; then the chosen config is trained with each seed,
early-stopped on validation PR-AUC (patience 3), thresholded on validation (F1-max) and evaluated
on TEST once per seed (ledger model name ``mlp_seed<k>``). Loss: BCEWithLogitsLoss with
pos_weight = negatives / positives (class imbalance). Sparse rows are densified per batch.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from scipy import sparse  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402
from torch import nn  # noqa: E402
from torch.utils.data import DataLoader, Dataset  # noqa: E402

from app.ml.evaluate import best_f1_threshold, bootstrap_ci, evaluate  # noqa: E402
from app.ml.features import load_meta, load_split  # noqa: E402
from app.ml.nn.torch_mlp import TorchMLP, get_device, set_seed  # noqa: E402
from app.ml.tracking import final_done, ledger_rows, log_run  # noqa: E402

GRID = [{"hidden": h, "lr": lr} for h in (32, 128) for lr in (1e-3, 3e-3)]
OUT = ROOT / "reports" / "baselines"


class SparseRows(Dataset):
    """Row i of a CSR matrix as a dense float tensor, plus its label."""

    def __init__(self, x: sparse.csr_matrix, y: np.ndarray) -> None:
        self.x = x.log1p().tocsr()
        self.y = y.astype(np.float32)

    def __len__(self) -> int:
        return self.x.shape[0]

    def __getitem__(self, i: int) -> int:
        return i

    def collate(self, idx: list[int]) -> tuple[torch.Tensor, torch.Tensor]:
        rows = self.x[idx].toarray().astype(np.float32)  # densify only this batch
        return torch.from_numpy(rows), torch.from_numpy(self.y[idx])


@torch.no_grad()
def scores(model: nn.Module, ds: SparseRows, device: torch.device) -> np.ndarray:
    model.eval()
    out = []
    for start in range(0, len(ds), 8192):
        xb, _ = ds.collate(list(range(start, min(start + 8192, len(ds)))))
        out.append(model(xb.to(device)).squeeze(1).cpu().numpy())
    return np.concatenate(out)


def train_one(cfg: dict, seed: int, train: SparseRows, val: SparseRows, device, max_epochs=30):  # type: ignore[no-untyped-def]
    set_seed(seed)
    model = TorchMLP(train.x.shape[1], cfg["hidden"], dropout=0.1).to(device)
    pos = float(train.y.sum())
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor((len(train.y) - pos) / max(pos, 1.0)))
    opt = torch.optim.Adam(model.parameters(), lr=cfg["lr"])
    g = torch.Generator().manual_seed(seed)
    loader = DataLoader(train, batch_size=512, shuffle=True, collate_fn=train.collate, generator=g)
    best, best_state, bad, history = -1.0, None, 0, []
    for epoch in range(max_epochs):
        model.train()
        t0 = time.perf_counter()
        for xb, yb in loader:
            opt.zero_grad()
            loss = loss_fn(model(xb.to(device)).squeeze(1), yb.to(device))
            loss.backward()
            opt.step()
        val_ap = float(average_precision_score(val.y, scores(model, val, device)))
        history.append({"epoch": epoch, "val_pr_auc": val_ap, "seconds": time.perf_counter() - t0})
        if val_ap > best + 1e-4:
            best, bad = val_ap, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= 3:  # early stopping on VALIDATION PR-AUC
                break
    model.load_state_dict(best_state)
    return model, best, history


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument(
        "--reproduce",
        action="store_true",
        help="P3: retrain the frozen config per seed; test F1 must be within +-0.01 of the ledger",
    )
    args = ap.parse_args(argv)
    if args.reproduce:
        return reproduce(args.dataset, args.seeds)
    if any(final_done(args.dataset, f"mlp_seed{s}") for s in args.seeds):
        raise SystemExit("test set already used for this MLP seed (see the ledger); refusing")
    torch.set_num_threads(max(1, torch.get_num_threads()))
    device = get_device()

    features = ROOT / "data" / "processed" / args.dataset / "features"
    meta = {k: v for k, v in load_meta(features).items() if k != "vocabulary_template_ids"}
    tr, va, te = (load_split(features, s) for s in ("train", "val", "test"))
    train, val, test = SparseRows(tr.x, tr.y), SparseRows(va.x, va.y), SparseRows(te.x, te.y)
    experiment = f"baselines-{args.dataset}"

    tried = []
    for cfg in GRID:  # tuning budget: 4 configs, seed 0, validation only
        t0 = time.perf_counter()
        model, val_ap, hist = train_one(cfg, 0, train, val, device)
        s_val = scores(model, val, device)
        thr = best_f1_threshold(val.y, s_val)
        vm = evaluate(val.y, s_val, thr)
        log_run(
            experiment=experiment,
            run_name=f"mlp-{json.dumps(cfg)}",
            params={"model": "mlp", "dataset": args.dataset, "seed": 0, "epochs": len(hist), **cfg},
            val_metrics={**vm.as_dict(), "fit_seconds": time.perf_counter() - t0},
            data_meta=meta,
            tags={"purpose": "tuning"},
        )
        tried.append((vm.pr_auc, vm.f1, cfg))
        print(
            f"mlp {json.dumps(cfg):30s} val PR-AUC {vm.pr_auc:.4f} F1 {vm.f1:.4f} "
            f"epochs {len(hist)} ({time.perf_counter() - t0:.0f}s)",
            flush=True,
        )
    _, _, cfg = max(tried, key=lambda t: (t[0], t[1]))

    per_seed = {}
    for seed in args.seeds:
        model, _, hist = train_one(cfg, seed, train, val, device)
        s_val, s_test = scores(model, val, device), scores(model, test, device)
        thr = best_f1_threshold(val.y, s_val)
        vm, tm = evaluate(val.y, s_val, thr), evaluate(test.y, s_test, thr)
        ci = bootstrap_ci(test.y, s_test, thr, n_boot=1000, seed=seed)
        log_run(
            experiment=experiment,
            run_name=f"mlp-seed{seed}-FINAL",
            params={
                "model": f"mlp_seed{seed}",
                "dataset": args.dataset,
                "seed": seed,
                "epochs": len(hist),
                **cfg,
            },
            model=model.state_dict(),
            val_metrics={"f1": vm.f1, "pr_auc": vm.pr_auc, "threshold": thr},
            test_metrics={
                **tm.as_dict(),
                "f1_ci_low": ci["f1"][0],
                "f1_ci_high": ci["f1"][1],
                "pr_auc_ci_low": ci["pr_auc"][0],
                "pr_auc_ci_high": ci["pr_auc"][1],
            },
            data_meta=meta,
            final=True,
            tags={"purpose": "final"},
        )
        per_seed[seed] = {
            "test": tm.as_dict(),
            "ci": ci,
            "epochs": len(hist),
            "sec_per_epoch": float(np.mean([h["seconds"] for h in hist])),
        }
        (OUT / "scores").mkdir(exist_ok=True)  # same layout as the baselines (novelty analysis)
        np.savez_compressed(
            OUT / "scores" / f"{args.dataset}_mlp_seed{seed}.npz",
            val=s_val,
            val_y=val.y,
            test=s_test,
            test_y=test.y,
            threshold=thr,
        )
        print(
            f"==> mlp seed {seed}: test F1 {tm.f1:.4f} [{ci['f1'][0]:.4f}, {ci['f1'][1]:.4f}] "
            f"PR-AUC {tm.pr_auc:.4f}",
            flush=True,
        )
        save_summary(args.dataset, cfg, per_seed, device)  # after EVERY seed (crash safety)
    return 0


def reproduce(dataset: str, seeds: list[int], tol: float = 0.01) -> int:
    """P3: retrain the FROZEN config (no tuning) per seed, threshold on validation exactly like the
    final run, score TEST and compare with the ledger's final F1. Logged with purpose=reproduction
    (not another model selection); weights and result files are not overwritten."""
    cfg = json.loads((OUT / f"{dataset}_results.json").read_text(encoding="utf-8"))["mlp"]["config"]
    finals = {
        r["model"]: r["test_f1"]
        for r in ledger_rows()
        if r["purpose"] == "final" and r.get("dataset") == dataset
    }
    torch.set_num_threads(max(1, torch.get_num_threads()))
    device = get_device()
    features = ROOT / "data" / "processed" / dataset / "features"
    meta = {k: v for k, v in load_meta(features).items() if k != "vocabulary_template_ids"}
    tr, va, te = (load_split(features, s) for s in ("train", "val", "test"))
    train, val, test = SparseRows(tr.x, tr.y), SparseRows(va.x, va.y), SparseRows(te.x, te.y)
    ok = True
    for seed in seeds:
        model, _, hist = train_one(cfg, seed, train, val, device)
        s_val, s_test = scores(model, val, device), scores(model, test, device)
        thr = best_f1_threshold(val.y, s_val)
        vm, tm = evaluate(val.y, s_val, thr), evaluate(test.y, s_test, thr)
        name = f"mlp_seed{seed}"
        diff = abs(tm.f1 - finals[name])
        ok &= diff <= tol
        log_run(
            experiment=f"baselines-{dataset}",
            run_name=f"mlp-seed{seed}-reproduction",
            params={"model": name, "dataset": dataset, "seed": seed, "epochs": len(hist), **cfg},
            val_metrics={"f1": vm.f1, "pr_auc": vm.pr_auc, "threshold": thr},
            test_metrics=tm.as_dict(),
            data_meta=meta,
            final=True,
            tags={"purpose": "reproduction"},
        )
        print(f"{name:17s} test F1 {tm.f1:.4f}  ledger {finals[name]:.4f}  diff {diff:.4f}")
    print("REPRODUCED" if ok else f"NOT REPRODUCED (diff > {tol})")
    return 0 if ok else 1


def save_summary(dataset: str, cfg: dict, per_seed: dict, device) -> None:  # type: ignore[no-untyped-def]
    f1s = [r["test"]["f1"] for r in per_seed.values()]
    aps = [r["test"]["pr_auc"] for r in per_seed.values()]
    summary = {
        "config": cfg,
        "seeds": per_seed,
        "f1_mean": float(np.mean(f1s)),
        "f1_min": min(f1s),
        "f1_max": max(f1s),
        "pr_auc_mean": float(np.mean(aps)),
        "pr_auc_min": min(aps),
        "pr_auc_max": max(aps),
        "device": str(device),
    }
    out = OUT / f"{dataset}_results.json"
    results = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    results["mlp"] = summary
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "seeds"}, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
