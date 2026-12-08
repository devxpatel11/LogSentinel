"""F1-F3: evaluation helpers, test-set policy and the MLflow logging helper."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.ml.evaluate import best_f1_threshold, bootstrap_ci, evaluate


def test_metrics_from_confusion_matrix() -> None:
    y = np.array([1, 1, 1, 0, 0, 0, 0, 0, 0, 0])
    scores = np.array([0.9, 0.8, 0.2, 0.7, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1])
    m = evaluate(y, scores, threshold=0.5)
    assert (m.tp, m.fp, m.fn, m.tn) == (2, 1, 1, 6)
    assert m.precision == pytest.approx(2 / 3) and m.recall == pytest.approx(2 / 3)
    assert m.f1 == pytest.approx(2 / 3)


def test_always_normal_has_high_accuracy_but_zero_recall() -> None:
    y = np.zeros(1000, dtype=int)
    y[:29] = 1  # 2.9 % anomalies, like HDFS
    m = evaluate(y, np.zeros(1000), threshold=0.5)
    accuracy = (m.tp + m.tn) / m.n
    assert accuracy == pytest.approx(0.971) and m.recall == 0 and m.f1 == 0


def test_random_scores_pr_auc_is_close_to_positive_rate() -> None:
    rng = np.random.default_rng(0)
    y = (rng.random(20000) < 0.05).astype(int)
    m = evaluate(y, rng.random(20000), threshold=0.5)
    assert abs(m.pr_auc - y.mean()) < 0.01


def test_threshold_comes_from_validation_and_maximises_f1() -> None:
    y = np.array([0, 0, 1, 1])
    s = np.array([0.1, 0.4, 0.35, 0.8])
    thr = best_f1_threshold(y, s)
    assert evaluate(y, s, thr).f1 == pytest.approx(max(evaluate(y, s, t).f1 for t in s))


def test_bootstrap_interval_contains_point_estimate() -> None:
    rng = np.random.default_rng(1)
    y = (rng.random(3000) < 0.1).astype(int)
    s = y * 0.6 + rng.random(3000) * 0.5
    m = evaluate(y, s, 0.55)
    ci = bootstrap_ci(y, s, 0.55, n_boot=200, seed=0)
    assert ci["f1"][0] <= m.f1 <= ci["f1"][1]
    assert ci["pr_auc"][0] <= m.pr_auc <= ci["pr_auc"][1]
    assert bootstrap_ci(y, s, 0.55, n_boot=50, seed=3) == bootstrap_ci(
        y, s, 0.55, n_boot=50, seed=3
    )


mlflow = pytest.importorskip("mlflow")


def test_mlflow_helper_logs_and_enforces_test_policy(tmp_path: Path) -> None:
    from app.ml.tracking import TestSetPolicyError, check_ledger, log_run

    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    common = dict(
        experiment="unit", tracking_uri=uri, artifact_root=tmp_path / "artifacts",
        ledger=tmp_path / "ledger.jsonl", data_meta={"cut": "2008-11-10"},
    )  # fmt: skip
    with pytest.raises(TestSetPolicyError):
        log_run(run_name="bad", params={"model": "m"}, val_metrics={"f1": 0.5},
                test_metrics={"f1": 0.4}, **common)  # fmt: skip
    run_id = log_run(run_name="tune", params={"model": "m", "C": 1}, val_metrics={"f1": 0.5},
                     model={"weights": [1, 2]}, **common)  # fmt: skip
    log_run(run_name="final", params={"model": "m"}, val_metrics={"f1": 0.5},
            test_metrics={"f1": 0.45}, final=True, tags={"purpose": "final"}, **common)  # fmt: skip

    run = mlflow.get_run(run_id)
    assert run.data.params["C"] == "1" and run.data.metrics["val_f1"] == 0.5
    assert not any(k.startswith("test_") for k in run.data.metrics)
    client = mlflow.tracking.MlflowClient(tracking_uri=uri)
    assert {a.path for a in client.list_artifacts(run_id)} == {"data_meta.json", "model.pkl"}
    assert check_ledger(tmp_path / "ledger.jsonl") == {"m": 1}

    log_run(run_name="final2", params={"model": "m"}, val_metrics={"f1": 0.5},
            test_metrics={"f1": 0.46}, final=True, tags={"purpose": "final"}, **common)  # fmt: skip
    with pytest.raises(AssertionError, match="more than once"):
        check_ledger(tmp_path / "ledger.jsonl")
    rows = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [r["purpose"] for r in rows] == ["final", "final"]


def test_ledger_is_per_dataset(tmp_path: Path) -> None:
    from app.ml.tracking import check_ledger, final_done, log_run

    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    common = dict(
        experiment="unit", tracking_uri=uri, artifact_root=tmp_path / "artifacts",
        ledger=tmp_path / "ledger.jsonl", data_meta={}, final=True, tags={"purpose": "final"},
    )  # fmt: skip
    assert not final_done("HDFS", "logreg", tmp_path / "ledger.jsonl")
    for ds in ("HDFS", "BGL"):
        log_run(run_name=ds, params={"model": "logreg", "dataset": ds}, val_metrics={"f1": 0.5},
                test_metrics={"f1": 0.4}, **common)  # fmt: skip
    assert check_ledger(tmp_path / "ledger.jsonl") == {"HDFS/logreg": 1, "BGL/logreg": 1}
    assert final_done("HDFS", "logreg", tmp_path / "ledger.jsonl")
    assert not final_done("HDFS", "pca", tmp_path / "ledger.jsonl")


def test_metrics_agree_with_scikit_learn() -> None:
    """I0 audit: one shared metric implementation, cross-checked against an independent one."""
    from sklearn.metrics import f1_score, precision_score, recall_score

    rng = np.random.default_rng(0)
    y = (rng.random(2000) < 0.05).astype(int)
    scores = rng.random(2000) + 0.6 * y
    m = evaluate(y, scores, threshold=0.7)
    pred = (scores >= 0.7).astype(int)
    assert m.precision == pytest.approx(precision_score(y, pred))
    assert m.recall == pytest.approx(recall_score(y, pred))
    assert m.f1 == pytest.approx(f1_score(y, pred))
