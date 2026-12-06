"""Build the model comparison table in docs/BASELINES.md (F3, G3, H4).

    python ml/training/report_baselines.py

Reads reports/baselines/<DS>_results.json (written by train_baselines.py, train_mlp.py and
eval_detector.py --final), checks the test ledger (each final model evaluated once) and counts the
MLflow runs. The generated part of docs/BASELINES.md sits between the AUTO markers; text outside
them (the hand-written analysis) is kept.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.ml.tracking import DEFAULT_URI, check_ledger  # noqa: E402

DOC = ROOT / "docs" / "BASELINES.md"
START, END = "<!-- AUTO:START (report_baselines.py) -->", "<!-- AUTO:END -->"
NAMES = {
    "logreg": "Logistic regression",
    "random_forest": "Random forest",
    "pca": "PCA reconstruction",
    "isolation_forest": "Isolation Forest",
    "mlp": "MLP (PyTorch, 3 seeds)",
    "lstm": "LSTM next-template (3 seeds)",
}
KIND = {
    "logreg": "supervised",
    "random_forest": "supervised",
    "pca": "unsupervised",
    "isolation_forest": "unsupervised",
    "mlp": "supervised",
    "lstm": "semi-supervised",
}


def ci(pair: list[float] | tuple[float, float]) -> str:
    return f"[{pair[0]:.3f}, {pair[1]:.3f}]"


def cfg_text(cfg: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in cfg.items())


def single_row(name: str, r: dict) -> str:
    t = r["test"]
    return (
        f"| {NAMES[name]} | {KIND[name]} | {cfg_text(r['config'])} | {r['val_pr_auc']:.3f} | "
        f"{t['precision']:.3f} | {t['recall']:.3f} | **{t['f1']:.3f}** {ci(r['ci']['f1'])} | "
        f"{t['pr_auc']:.3f} {ci(r['ci']['pr_auc'])} | {int(t['tp'])} / {int(t['fp'])} / "
        f"{int(t['fn'])} / {int(t['tn'])} |"
    )


def seeded_row(name: str, r: dict) -> str:
    seeds = r["seeds"]
    first = seeds[sorted(seeds, key=int)[0]]
    t = first.get("test") or first["metrics"]
    cfg = f"h={r['h']}, g={r['g']}, k={r['k']}" if name == "lstm" else cfg_text(r["config"])
    return (
        f"| {NAMES[name]} | {KIND[name]} | {cfg} | - | {t['precision']:.3f} | "
        f"{t['recall']:.3f} | **{r['f1_mean']:.3f}** "
        f"(seeds {r['f1_min']:.3f} to {r['f1_max']:.3f}; "
        f"seed 0 CI {ci(first['ci']['f1'])}) | {r['pr_auc_mean']:.3f} ({r['pr_auc_min']:.3f} to "
        f"{r['pr_auc_max']:.3f}) | {int(t['tp'])} / {int(t['fp'])} / {int(t['fn'])} / "
        f"{int(t['tn'])} (seed 0) |"
    )


def mlflow_runs() -> dict[str, int]:
    try:
        os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
        import mlflow
    except ImportError:
        return {}
    uri = os.environ.get("MLFLOW_TRACKING_URI", DEFAULT_URI)
    if not uri.startswith("sqlite:///") or not (ROOT / uri.removeprefix("sqlite:///")).exists():
        return {}
    client = mlflow.tracking.MlflowClient(tracking_uri=uri)
    counts = {}
    for exp in client.search_experiments():
        if exp.name == "Default":
            continue
        counts[exp.name] = len(client.search_runs([exp.experiment_id], max_results=5000))
    return counts


def build() -> str:
    parts = []
    for ds in ("HDFS", "BGL"):
        path = ROOT / "reports" / "baselines" / f"{ds}_results.json"
        if not path.exists():
            continue
        res = json.loads(path.read_text(encoding="utf-8"))
        meta = res.get("_meta", {})
        rand = meta.get("random_guess_pr_auc")
        test = meta.get("splits", {}).get("test", {})
        parts.append(
            f"### {ds} (test split: {test.get('sessions', '?'):,} sessions, "
            f"{test.get('anomalous', '?'):,} anomalous)\n"
        )
        parts.append(
            "| Model | Type | Chosen config (on validation) | Val PR-AUC | Test precision | "
            "Test recall | Test F1 [95% CI] | Test PR-AUC [95% CI] | TP / FP / FN / TN |"
        )
        parts.append("|---|---|---|---:|---:|---:|---|---|---|")
        for name in NAMES:
            if name not in res:
                continue
            r = res[name]
            parts.append(seeded_row(name, r) if "seeds" in r else single_row(name, r))
        if rand is not None:
            parts.append(
                f"| Random guess (reference) | - | - | - | {rand:.4f} | - | - | {rand:.4f} | - |"
            )
        parts.append("")
    try:
        finals = check_ledger()
        ledger = f"Test ledger OK: {len(finals)} final models, each evaluated on test exactly once."
    except FileNotFoundError:
        ledger = "Test ledger: not found."
    runs = mlflow_runs()
    run_text = ", ".join(f"{k}: {v}" for k, v in sorted(runs.items())) or "store not found"
    parts.append(f"{ledger} MLflow runs per experiment: {run_text} (total {sum(runs.values())}).")
    return "\n".join(parts)


def main() -> int:
    table = build()
    text = DOC.read_text(encoding="utf-8") if DOC.exists() else f"# Baselines\n\n{START}\n{END}\n"
    if START not in text:
        text += f"\n{START}\n{END}\n"
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    DOC.write_text(f"{head}{START}\n{table}\n{END}{tail}", encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
