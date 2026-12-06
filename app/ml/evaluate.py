"""Honest evaluation for rare anomalies (F0-F2).

* Metrics are per SESSION (one score and one label per session), never per event.
* The decision threshold is chosen on VALIDATION (the F1-maximising one) and then frozen; the test
  set only ever sees the frozen threshold.
* Uncertainty: 95% bootstrap confidence intervals, resampling test sessions with replacement.
* Reference: a random scorer has PR-AUC equal to the positive rate, so every table shows it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_curve


@dataclass
class Metrics:
    threshold: float
    precision: float
    recall: float
    f1: float
    pr_auc: float
    tp: int
    fp: int
    fn: int
    tn: int
    positives: int
    n: int

    def as_dict(self, prefix: str = "") -> dict[str, float]:
        return {f"{prefix}{k}": float(v) for k, v in asdict(self).items()}


def best_f1_threshold(y: np.ndarray, scores: np.ndarray) -> float:
    """Threshold maximising F1 on (validation) data. Predict anomaly when score >= threshold."""
    precision, recall, thresholds = precision_recall_curve(y, scores)
    p, r = precision[:-1], recall[:-1]  # the last point has no threshold
    f1 = np.divide(2 * p * r, p + r, out=np.zeros_like(p), where=(p + r) > 0)
    return float(thresholds[int(np.argmax(f1))])


def evaluate(y: np.ndarray, scores: np.ndarray, threshold: float) -> Metrics:
    pred = scores >= threshold
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    pr_auc = float(average_precision_score(y, scores)) if y.any() else 0.0
    return Metrics(
        float(threshold),
        precision,
        recall,
        f1,
        pr_auc,
        int(tp),
        int(fp),
        int(fn),
        int(tn),
        int(y.sum()),
        len(y),
    )


def _f1(y: np.ndarray, pred: np.ndarray) -> float:
    tp = np.count_nonzero(pred & (y == 1))
    fp = np.count_nonzero(pred & (y == 0))
    fn = np.count_nonzero(~pred & (y == 1))
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def bootstrap_ci(
    y: np.ndarray,
    scores: np.ndarray,
    threshold: float,
    n_boot: int = 1000,
    seed: int = 0,
    alpha: float = 0.05,
) -> dict[str, tuple[float, float]]:
    """Percentile CIs for F1 (frozen threshold) and PR-AUC, resampling sessions."""
    rng = np.random.default_rng(seed)
    n = len(y)
    pred = scores >= threshold
    f1s, aps = np.empty(n_boot), np.empty(n_boot)
    for b in range(n_boot):
        idx = rng.integers(0, n, size=n)
        yb = y[idx]
        f1s[b] = _f1(yb, pred[idx])
        aps[b] = average_precision_score(yb, scores[idx]) if yb.any() else 0.0
    lo, hi = 100 * alpha / 2, 100 * (1 - alpha / 2)
    return {
        "f1": (float(np.percentile(f1s, lo)), float(np.percentile(f1s, hi))),
        "pr_auc": (float(np.percentile(aps, lo)), float(np.percentile(aps, hi))),
    }
