"""Evaluate the frozen LSTM detector (H3, H4).

    python ml/training/eval_detector.py --dataset HDFS --split val            # any time
    python ml/training/eval_detector.py --dataset HDFS --split test --final   # ONCE

The detector config (h, g, k) and the per-seed weights come from train_lstm.py; nothing is tuned
here. With --final the test metrics of every seed go to MLflow and the test ledger (model names
``lstm_seed<k>``); a second --final run is refused. Also measured: CPU inference throughput
(sessions/s, one session per call vs batched) and an error analysis of 5 false positives and
5 false negatives (seed 0), written to reports/lstm/<DS>_errors.json.

Scores: k = 1 -> the worst rank of a true next template (flag if rank > g, i.e. >= g + 1);
k > 1 -> the number of top-g misses (flag if >= k). PR-AUC uses the same score.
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

from app.ml.evaluate import bootstrap_ci, evaluate  # noqa: E402
from app.ml.features import load_meta, load_split  # noqa: E402
from app.ml.nn.lstm import NextTemplateLSTM, score_sessions, to_lstm_ids  # noqa: E402
from app.ml.tracking import final_done, log_run  # noqa: E402

OUT = ROOT / "reports" / "lstm"


def load_model(cfg: dict, seed: int) -> NextTemplateLSTM:
    model = NextTemplateLSTM(cfg["vocab"], **cfg["arch"])
    model.load_state_dict(torch.load(ROOT / cfg["seeds"][str(seed)]["weights"], weights_only=True))
    model.eval()
    return model


def detector_scores(scores, g: int, k: int) -> tuple[np.ndarray, float]:  # type: ignore[no-untyped-def]
    if k == 1:
        return scores.worst_rank.astype(float), float(g + 1)
    return scores.misses(g).astype(float), float(k)


def throughput(model, split, h: int, n: int = 2000) -> dict[str, float]:  # type: ignore[no-untyped-def]
    events = to_lstm_ids(split.events)
    sub = np.arange(min(n, len(split.y)))
    t0 = time.perf_counter()
    for i in sub:  # one session per call
        score_sessions(
            model,
            events[split.offsets[i] : split.offsets[i + 1]],
            np.array([0, split.offsets[i + 1] - split.offsets[i]]),
            h,
        )
    single = len(sub) / (time.perf_counter() - t0)
    off = split.offsets[: len(sub) + 1]
    t0 = time.perf_counter()
    score_sessions(model, events[: off[-1]], off, h)  # all sessions in one batched call
    batched = len(sub) / (time.perf_counter() - t0)
    return {
        "sessions_per_s_single": round(single, 1),
        "sessions_per_s_batched": round(batched, 1),
        "sessions_measured": int(len(sub)),
    }


def error_analysis(split, scores, g, k, meta, templates, n=5) -> dict:  # type: ignore[no-untyped-def]
    vocab_ids = meta["vocabulary_template_ids"]  # feature column c -> template id vocab_ids[c-1]

    def text(lstm_id: int) -> str:
        if lstm_id == 1:
            return "<UNK>"
        return templates.get(str(vocab_ids[lstm_id - 2]), "?")

    pred = scores.flagged(g, k)
    out = {}
    for kind, mask in (
        ("false_positives", pred & (split.y == 0)),
        ("false_negatives", ~pred & (split.y == 1)),
    ):
        items = []
        for i in np.flatnonzero(mask)[:n]:
            seq = to_lstm_ids(split.sequence(int(i)))
            ranks = scores.ranks_by_window[scores.owner == i]
            worst = int(np.argmax(ranks)) if len(ranks) else -1
            items.append(
                {
                    "session": str(split.keys[i]),
                    "length": int(len(seq)),
                    "worst_rank": int(scores.worst_rank[i]),
                    "worst_position": worst,
                    "event_at_worst": text(int(seq[worst])) if worst >= 0 else None,
                    "distinct_templates": sorted({text(int(t)) for t in seq}),
                }
            )
        out[kind] = items
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], default="HDFS")
    ap.add_argument("--split", choices=["val", "test"], default="val")
    ap.add_argument("--final", action="store_true")
    args = ap.parse_args(argv)
    if args.split == "test" and not args.final:
        raise SystemExit("the test split is only evaluated with --final (once)")

    cfg = json.loads((OUT / f"{args.dataset}_config.json").read_text(encoding="utf-8"))
    h, g, k = cfg["h"], cfg["g"], cfg["k"]
    if args.final and any(final_done(args.dataset, f"lstm_seed{s}") for s in cfg["seeds"]):
        raise SystemExit("test set already used for the LSTM (see the ledger); refusing")

    features = ROOT / "data" / "processed" / args.dataset / "features"
    meta = load_meta(features)
    meta_small = {k2: v for k2, v in meta.items() if k2 != "vocabulary_template_ids"}
    split = load_split(features, args.split)
    templates = json.loads(
        (ROOT / "data" / "processed" / args.dataset / "templates.json").read_text(encoding="utf-8")
    )
    torch.set_num_threads(max(1, torch.get_num_threads()))

    per_seed, analysis, speed = {}, None, None
    for seed in sorted(int(s) for s in cfg["seeds"]):
        model = load_model(cfg, seed)
        t0 = time.perf_counter()
        scores = score_sessions(model, to_lstm_ids(split.events), split.offsets, h)
        secs = time.perf_counter() - t0
        s, thr = detector_scores(scores, g, k)
        m = evaluate(split.y, s, thr)
        ci = bootstrap_ci(split.y, s, thr, n_boot=1000, seed=seed)
        per_seed[seed] = {"metrics": m.as_dict(), "ci": ci, "score_seconds": round(secs, 1)}
        sdir = ROOT / "reports" / "baselines" / "scores"  # same layout as the other models
        sdir.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            sdir / f"{args.dataset}_lstm_seed{seed}_{args.split}.npz",
            scores=s,
            y=split.y,
            threshold=thr,
        )
        print(
            f"seed {seed}: {args.split} F1 {m.f1:.4f} [{ci['f1'][0]:.4f}, {ci['f1'][1]:.4f}] "
            f"P {m.precision:.4f} R {m.recall:.4f} PR-AUC {m.pr_auc:.4f}",
            flush=True,
        )
        if args.final:
            log_run(
                experiment=f"lstm-{args.dataset}",
                run_name=f"lstm-seed{seed}-FINAL",
                params={
                    "model": f"lstm_seed{seed}",
                    "dataset": args.dataset,
                    "h": h,
                    "g": g,
                    "k": k,
                    "seed": seed,
                },
                val_metrics={"f1": cfg["seeds"][str(seed)]["val_f1"]},
                test_metrics={
                    **m.as_dict(),
                    "f1_ci_low": ci["f1"][0],
                    "f1_ci_high": ci["f1"][1],
                    "pr_auc_ci_low": ci["pr_auc"][0],
                    "pr_auc_ci_high": ci["pr_auc"][1],
                },
                data_meta=meta_small,
                final=True,
                tags={"purpose": "final"},
            )
        if seed == 0:
            analysis = error_analysis(split, scores, g, k, meta, templates)
            speed = throughput(model, split, h)

    f1s = [v["metrics"]["f1"] for v in per_seed.values()]
    aps = [v["metrics"]["pr_auc"] for v in per_seed.values()]
    summary = {
        "split": args.split,
        "h": h,
        "g": g,
        "k": k,
        "seeds": per_seed,
        "f1_mean": float(np.mean(f1s)),
        "f1_min": min(f1s),
        "f1_max": max(f1s),
        "pr_auc_mean": float(np.mean(aps)),
        "pr_auc_min": min(aps),
        "pr_auc_max": max(aps),
        "throughput": speed,
        "random_guess_pr_auc": float(split.y.mean()),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{args.dataset}_{args.split}_results.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (OUT / f"{args.dataset}_{args.split}_errors.json").write_text(
        json.dumps(analysis, indent=2), encoding="utf-8"
    )
    if args.final:
        res_path = ROOT / "reports" / "baselines" / f"{args.dataset}_results.json"
        results = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
        results["lstm"] = {k2: v for k2, v in summary.items() if k2 != "throughput"}
        res_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k2: v for k2, v in summary.items() if k2 != "seeds"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
