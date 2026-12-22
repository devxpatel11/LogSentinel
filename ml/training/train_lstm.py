"""Train the DeepLog-style LSTM (H2) and tune the detector on validation (H3).

    python ml/training/train_lstm.py --dataset HDFS --seeds 0 1 2

1. Tuning (seed 0, VALIDATION only): for each window length h in --hs, train on windows of normal
   training sessions, early-stopped on validation next-template accuracy (normal validation
   sessions); then sweep g = 1..20 and k in {1, 2} on validation sessions and keep the (h, g, k)
   with the best validation F1.
2. Seeds: retrain the frozen h with every seed; save weights to models/lstm/ and the frozen
   detector config to reports/lstm/<DS>_config.json. The TEST split is not read here; it is
   evaluated once by ml/training/eval_detector.py --split test --final.
3. --reproduce (P3): retrain the frozen h with every seed in memory (weights and config are not
   overwritten), score TEST with the frozen (g, k) and compare with the ledger's final F1 (+-0.01);
   logged with purpose=reproduction, which is not another evaluation for model selection.

Next-template baselines reported next to the LSTM's validation accuracy: the globally most frequent
next template, and the most frequent successor of the last event (bigram).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from torch.utils.data import DataLoader  # noqa: E402

from app.ml.evaluate import evaluate  # noqa: E402
from app.ml.features import load_meta, load_split  # noqa: E402
from app.ml.nn.lstm import (  # noqa: E402
    NextTemplateLSTM,
    WindowDataset,
    score_sessions,
    session_windows,
    target_ranks,
    to_lstm_ids,
)
from app.ml.nn.torch_mlp import set_seed  # noqa: E402
from app.ml.tracking import ledger_rows, log_run  # noqa: E402

MODELS = ROOT / "models" / "lstm"
OUT = ROOT / "reports" / "lstm"
ARCH = {"emb": 32, "hidden": 64, "layers": 2}


def weighted_accuracy(model, ds: WindowDataset) -> float:  # type: ignore[no-untyped-def]
    ranks = target_ranks(model, ds.x.numpy(), ds.y.numpy())
    w = ds.w.numpy()
    return float(((ranks == 1) * w).sum() / w.sum())


def frequency_baselines(train: WindowDataset, val: WindowDataset) -> dict[str, float]:
    tx, ty, tw = train.x.numpy(), train.y.numpy(), train.w.numpy()
    overall = Counter()
    succ: dict[int, Counter] = defaultdict(Counter)
    for last, y, w in zip(tx[:, -1], ty, tw, strict=True):
        overall[int(y)] += float(w)
        succ[int(last)][int(y)] += float(w)
    top = overall.most_common(1)[0][0]
    vx, vy, vw = val.x.numpy(), val.y.numpy(), val.w.numpy()
    global_acc = float(((vy == top) * vw).sum() / vw.sum())
    pred = np.array([succ[int(c)].most_common(1)[0][0] if succ[int(c)] else top for c in vx[:, -1]])
    bigram_acc = float(((vy == pred) * vw).sum() / vw.sum())
    return {"most_frequent": global_acc, "bigram": bigram_acc}


BATCH, STEPS_PER_EPOCH = 1024, 100  # one "epoch" = 100 x 1,024 = 102,400 sampled windows


def train_model(h, seed, vocab, train_ds, val_ds, lr=1e-3, max_epochs=50, patience=5):  # type: ignore[no-untyped-def]
    """Adam + cross-entropy on windows SAMPLED in proportion to their count.

    Identical windows are stored once with a count (HDFS: 7.1 M windows -> about 5 k unique).
    Sampling unique windows with probability count / total (with replacement) draws from exactly
    the same distribution as shuffling all 7.1 M windows, so the expected gradient is unchanged,
    but each epoch has STEPS_PER_EPOCH real gradient steps. (A single weighted pass over the 5 k
    unique windows would be only ~5 steps per epoch, which stopped training far too early.)
    """
    set_seed(seed)
    model = NextTemplateLSTM(vocab, **ARCH)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    g = torch.Generator().manual_seed(seed)
    sampler = torch.utils.data.WeightedRandomSampler(
        train_ds.w.double(), num_samples=BATCH * STEPS_PER_EPOCH, replacement=True, generator=g
    )
    loader = DataLoader(train_ds, batch_size=BATCH, sampler=sampler)
    best, state, bad, hist = -1.0, None, 0, []
    for epoch in range(max_epochs):
        model.train()
        t0, total, steps = time.perf_counter(), 0.0, 0
        for xb, yb, _ in loader:  # weights already used by the sampler
            opt.zero_grad()
            loss = torch.nn.functional.cross_entropy(model(xb), yb)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total, steps = total + loss.item(), steps + 1
        secs = time.perf_counter() - t0
        acc = weighted_accuracy(model, val_ds)  # validation never updates weights
        hist.append({"epoch": epoch, "train_loss": total / steps, "val_acc": acc, "seconds": secs})
        print(
            f"    h={h} seed={seed} epoch {epoch:2d} loss {total / steps:.4f} "
            f"val acc {acc:.4f} ({secs:.1f}s)",
            flush=True,
        )
        if acc > best + 1e-4:
            best, bad = acc, 0
            state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= patience:
                break
    model.load_state_dict(state)
    return model, best, hist


def sweep(model, split, h) -> tuple[list[dict], object]:  # type: ignore[no-untyped-def]
    scores = score_sessions(model, to_lstm_ids(split.events), split.offsets, h)
    rows = []
    for g in range(1, 21):  # 1..20: the optimum must lie inside the grid, not on its edge
        for k in (1, 2):
            pred = scores.flagged(g, k)
            m = evaluate(split.y, pred.astype(float), 0.5)
            rows.append({"g": g, "k": k, "f1": m.f1, "precision": m.precision, "recall": m.recall})
    return rows, scores


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--hs", type=int, nargs="+", default=[5, 10])
    ap.add_argument("--reproduce", action="store_true", help="P3: see the module docstring")
    ap.add_argument(
        "--save-missing-weights",
        action="store_true",
        help="with --reproduce: write a seed's weights to its configured path ONLY if that file is "
        "missing (a fresh clone has no models/); an existing file is never overwritten",
    )
    args = ap.parse_args(argv)
    if args.reproduce:
        return reproduce(args.dataset, args.seeds, save_missing=args.save_missing_weights)
    torch.set_num_threads(max(1, torch.get_num_threads()))

    features = ROOT / "data" / "processed" / args.dataset / "features"
    meta = {k: v for k, v in load_meta(features).items() if k != "vocabulary_template_ids"}
    vocab = meta["vocabulary_size"] + 1  # + PAD (UNK already counted)
    train, val = load_split(features, "train"), load_split(features, "val")
    normal_train = np.load(features / "train_normal_idx.npy")
    normal_val = np.flatnonzero(val.y == 0)
    tr_events, va_events = to_lstm_ids(train.events), to_lstm_ids(val.events)
    OUT.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    experiment = f"lstm-{args.dataset}"

    tuning, cache = [], {}
    for h in args.hs:
        train_ds = WindowDataset.from_sessions(tr_events, train.offsets, h, normal_train)
        val_ds = WindowDataset.from_sessions(va_events, val.offsets, h, normal_val)
        x_all, _, _ = session_windows(tr_events, train.offsets, h, normal_train)
        print(f"h={h}: {len(x_all):,} training windows -> {len(train_ds):,} unique", flush=True)
        base = frequency_baselines(train_ds, val_ds)
        t0 = time.perf_counter()
        model, acc, hist = train_model(h, 0, vocab, train_ds, val_ds)
        rows, _ = sweep(model, val, h)
        best = max(rows, key=lambda r: (r["f1"], -r["g"]))
        sec_epoch = float(np.mean([e["seconds"] for e in hist]))
        log_run(
            experiment=experiment,
            run_name=f"lstm-h{h}-seed0-tuning",
            params={
                "model": "lstm",
                "dataset": args.dataset,
                "h": h,
                "seed": 0,
                "lr": 1e-3,
                "epochs": len(hist),
                **ARCH,
            },
            val_metrics={
                "next_acc": acc,
                "f1": best["f1"],
                "g": best["g"],
                "k": best["k"],
                "sec_per_epoch": sec_epoch,
                "baseline_most_frequent": base["most_frequent"],
                "baseline_bigram": base["bigram"],
            },
            data_meta=meta,
            tags={"purpose": "tuning"},
        )
        tuning.append(
            {
                "h": h,
                "val_next_acc": acc,
                "baselines": base,
                "best": best,
                "sweep": rows,
                "epochs": len(hist),
                "sec_per_epoch": sec_epoch,
                "train_windows": int(len(x_all)),
                "unique_train_windows": len(train_ds),
                "val_windows_normal": int(val_ds.w.sum()),
                "minutes": (time.perf_counter() - t0) / 60,
            }
        )
        cache[h] = (train_ds, val_ds)
        print(
            f"  h={h}: val next acc {acc:.4f} (most frequent {base['most_frequent']:.4f}, "
            f"bigram {base['bigram']:.4f}); best g={best['g']} k={best['k']} "
            f"val F1 {best['f1']:.4f}",
            flush=True,
        )

    chosen = max(tuning, key=lambda t: (t["best"]["f1"], -t["h"]))
    h, g, k = chosen["h"], chosen["best"]["g"], chosen["best"]["k"]
    train_ds, val_ds = cache[h]
    seeds = {}
    for seed in args.seeds:
        model, acc, hist = train_model(h, seed, vocab, train_ds, val_ds)
        rows, _ = sweep(model, val, h)
        val_f1 = next(r["f1"] for r in rows if r["g"] == g and r["k"] == k)
        path = MODELS / f"{args.dataset}_h{h}_seed{seed}.pt"
        torch.save(model.state_dict(), path)
        sec_epoch = float(np.mean([e["seconds"] for e in hist]))
        seeds[seed] = {
            "weights": str(path.relative_to(ROOT)),
            "val_next_acc": acc,
            "val_f1": val_f1,
            "epochs": len(hist),
            "sec_per_epoch": sec_epoch,
            "history": hist,
        }
        log_run(
            experiment=experiment,
            run_name=f"lstm-h{h}-seed{seed}",
            params={
                "model": "lstm",
                "dataset": args.dataset,
                "h": h,
                "g": g,
                "k": k,
                "seed": seed,
                "lr": 1e-3,
                "epochs": len(hist),
                **ARCH,
            },
            val_metrics={"next_acc": acc, "f1": val_f1, "sec_per_epoch": sec_epoch},
            data_meta=meta,
            tags={"purpose": "seed-training"},
        )
        print(f"  seed {seed}: val next acc {acc:.4f}, val F1 {val_f1:.4f}", flush=True)

    config = {
        "dataset": args.dataset,
        "h": h,
        "g": g,
        "k": k,
        "vocab": vocab,
        "arch": ARCH,
        "lr": 1e-3,
        "seeds": seeds,
        "tuning": tuning,
        "cut_times": meta["cut_times"],
    }
    (OUT / f"{args.dataset}_config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    plot_curves(args.dataset, h, seeds)
    print(
        json.dumps(
            {"h": h, "g": g, "k": k, "val_f1_by_seed": {s: v["val_f1"] for s, v in seeds.items()}},
            indent=2,
        )
    )
    return 0


def reproduce(dataset: str, seeds: list[int], tol: float = 0.01, save_missing: bool = False) -> int:
    from eval_detector import detector_scores  # ml/training/eval_detector.py (same folder)

    cfg = json.loads((OUT / f"{dataset}_config.json").read_text(encoding="utf-8"))
    h, g, k, vocab = cfg["h"], cfg["g"], cfg["k"], cfg["vocab"]
    finals = {
        r["model"]: r["test_f1"]
        for r in ledger_rows()
        if r["purpose"] == "final" and r.get("dataset") == dataset
    }
    torch.set_num_threads(max(1, torch.get_num_threads()))
    features = ROOT / "data" / "processed" / dataset / "features"
    meta = {k2: v for k2, v in load_meta(features).items() if k2 != "vocabulary_template_ids"}
    train, val, test = (load_split(features, s) for s in ("train", "val", "test"))
    normal_train = np.load(features / "train_normal_idx.npy")
    normal_val = np.flatnonzero(val.y == 0)
    train_ds = WindowDataset.from_sessions(
        to_lstm_ids(train.events), train.offsets, h, normal_train
    )
    val_ds = WindowDataset.from_sessions(to_lstm_ids(val.events), val.offsets, h, normal_val)
    ok = True
    for seed in seeds:
        model, acc, hist = train_model(h, seed, vocab, train_ds, val_ds, lr=cfg["lr"])
        model.eval()
        saved = ROOT / Path(cfg["seeds"][str(seed)]["weights"].replace("\\", "/"))
        if saved.exists():  # how close are the retrained weights to the Week 7 ones?
            old = torch.load(saved, weights_only=True)
            wdiff = max(float((old[n] - t).abs().max()) for n, t in model.state_dict().items())
            print(f"    seed {seed}: max abs weight difference vs {saved.name}: {wdiff:.3g}")
        elif save_missing:
            saved.parent.mkdir(parents=True, exist_ok=True)
            torch.save(model.state_dict(), saved)
            print(f"    seed {seed}: weights were missing, saved to {saved.relative_to(ROOT)}")
        s, thr = detector_scores(
            score_sessions(model, to_lstm_ids(test.events), test.offsets, h), g, k
        )
        m = evaluate(test.y, s, thr)
        name = f"lstm_seed{seed}"
        diff = abs(m.f1 - finals[name])
        ok &= diff <= tol
        log_run(
            experiment=f"lstm-{dataset}",
            run_name=f"lstm-seed{seed}-reproduction",
            params={
                "model": name,
                "dataset": dataset,
                "h": h,
                "g": g,
                "k": k,
                "seed": seed,
                "epochs": len(hist),
            },
            val_metrics={"next_acc": acc},
            test_metrics=m.as_dict(),
            data_meta=meta,
            final=True,
            tags={"purpose": "reproduction"},
        )
        print(f"{name:17s} test F1 {m.f1:.4f}  ledger {finals[name]:.4f}  diff {diff:.4f}")
    print("REPRODUCED" if ok else f"NOT REPRODUCED (diff > {tol})")
    return 0 if ok else 1


def plot_curves(dataset: str, h: int, seeds: dict) -> None:
    """Training loss and validation next-template accuracy per epoch, one line per seed."""
    import matplotlib.pyplot as plt
    import plotstyle  # ml/training/plotstyle.py (same folder)
    from matplotlib.ticker import MaxNLocator

    plotstyle.setup()
    colors = [plotstyle.BLUE, plotstyle.ORANGE, plotstyle.AQUA]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.8))
    for (seed, info), c in zip(sorted(seeds.items()), colors, strict=False):
        ep = [e["epoch"] + 1 for e in info["history"]]
        a1.plot(
            ep,
            [e["train_loss"] for e in info["history"]],
            marker="o",
            color=c,
            label=f"seed {seed}",
        )
        a2.plot(
            ep, [e["val_acc"] for e in info["history"]], marker="o", color=c, label=f"seed {seed}"
        )
    a1.set(title=f"Training loss (cross-entropy), h={h}", xlabel="epoch", ylabel="loss")
    a2.set(title="Validation next-template accuracy", xlabel="epoch", ylabel="top-1 accuracy")
    for ax in (a1, a2):
        ax.legend()
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    fig.tight_layout()
    out = ROOT / "docs" / "figures" / f"{dataset}_lstm_training_curves.png"
    fig.savefig(out)
    print(out.relative_to(ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
