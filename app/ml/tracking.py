"""MLflow logging helper (F3) and the test-set ledger.

``log_run`` records one training run: parameters, validation metrics, the data metadata JSON (as an
artefact) and the model. Test metrics are REFUSED unless ``final=True``; a final run also appends
a line to the test ledger (``reports/baselines/test_ledger.jsonl``) so a script can assert that each
final model touched the test set exactly once per dataset (``check_ledger``, ``final_done``).

Tracking store: ``MLFLOW_TRACKING_URI`` (default ``sqlite:///mlruns/mlflow.db``; artefacts in
``mlruns/artifacts``). Browse with ``mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db``.
Only documented MLflow APIs are used: set_tracking_uri, get_experiment_by_name, create_experiment,
start_run, log_params, log_metrics, set_tags, log_dict, log_artifact.
"""

from __future__ import annotations

import json
import os
import pickle
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URI = "sqlite:///mlruns/mlflow.db"
LEDGER = ROOT / "reports" / "baselines" / "test_ledger.jsonl"


class TestSetPolicyError(RuntimeError):
    """Raised when test metrics are logged outside a final run."""


def _mlflow(tracking_uri: str | None):  # type: ignore[no-untyped-def]
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    import mlflow

    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI", DEFAULT_URI)
    if uri.startswith("sqlite:///") and not uri.startswith("sqlite:////"):
        Path(uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(uri)
    return mlflow


def _experiment(mlflow, name: str, artifact_root: Path) -> str:  # type: ignore[no-untyped-def]
    exp = mlflow.get_experiment_by_name(name)
    if exp is not None:
        return exp.experiment_id
    artifact_root.mkdir(parents=True, exist_ok=True)
    return mlflow.create_experiment(name, artifact_location=artifact_root.resolve().as_uri())


def log_run(
    *,
    experiment: str,
    run_name: str,
    params: dict,
    val_metrics: dict[str, float],
    data_meta: dict,
    model: object | None = None,
    test_metrics: dict[str, float] | None = None,
    final: bool = False,
    tags: dict[str, str] | None = None,
    tracking_uri: str | None = None,
    artifact_root: Path | None = None,
    ledger: Path | None = None,
) -> str:
    """Log one run; returns the MLflow run id."""
    if test_metrics and not final:
        raise TestSetPolicyError("test metrics may only be logged by a final run (final=True)")
    mlflow = _mlflow(tracking_uri)
    exp_id = _experiment(mlflow, experiment, artifact_root or ROOT / "mlruns" / "artifacts")
    with mlflow.start_run(experiment_id=exp_id, run_name=run_name) as run:
        mlflow.log_params({k: str(v) for k, v in params.items()})
        mlflow.log_metrics({f"val_{k}": float(v) for k, v in val_metrics.items()})
        mlflow.set_tags({"final": str(final), **(tags or {})})
        mlflow.log_dict(data_meta, "data_meta.json")
        if model is not None:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "model.pkl"
                path.write_bytes(pickle.dumps(model))
                mlflow.log_artifact(str(path))
        if final and test_metrics:
            mlflow.log_metrics({f"test_{k}": float(v) for k, v in test_metrics.items()})
            record = {
                "dataset": params.get("dataset"),
                "model": params.get("model"),
                "run_id": run.info.run_id,
                "purpose": (tags or {}).get("purpose", "final"),
                "time": datetime.now(UTC).isoformat(timespec="seconds"),
                "test_f1": test_metrics.get("f1"),
            }
            path = ledger or LEDGER
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        return run.info.run_id


def _key(row: dict) -> str:
    return f"{row['dataset']}/{row['model']}" if row.get("dataset") else str(row["model"])


def ledger_rows(path: Path | None = None) -> list[dict]:
    path = path or LEDGER
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def final_done(dataset: str, model: str, path: Path | None = None) -> bool:
    """True if (dataset, model) already had its one final test evaluation."""
    return any(
        r["purpose"] == "final" and r.get("dataset") == dataset and r["model"] == model
        for r in ledger_rows(path)
    )


def check_ledger(path: Path | None = None) -> dict[str, int]:
    """Each (dataset, model) has exactly one 'final' test evaluation; reproductions are separate."""
    rows = ledger_rows(path)
    finals = Counter(_key(r) for r in rows if r["purpose"] == "final")
    bad = {m: n for m, n in finals.items() if n != 1}
    if bad:
        raise AssertionError(f"test set used more than once for: {bad}")
    return dict(finals)
