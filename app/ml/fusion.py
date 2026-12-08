"""Deterministic score fusion (I1): pure functions, no learning beyond a sorted array.

Scores from different models are not comparable: logistic regression outputs a probability, PCA a
reconstruction error, the LSTM a rank. Each score is therefore first mapped through the empirical
CDF of that model's VALIDATION scores (rank normalisation): ``n(s)`` = share of validation sessions
scoring <= s, a number in [0, 1] that means the same for every model.

Three rules combine two normalised scores ``na``, ``nb``:

* ``or``: anomalous if model A fires at its own frozen threshold OR model B fires at its own.
  As a score: ``max(fire_a + na, fire_b + nb)`` with threshold 1.0, so ``score >= 1`` is exactly
  the OR decision and the score still ranks sessions for PR-AUC.
* ``max``: ``max(na, nb)``; threshold chosen on validation.
* ``weighted``: ``w * na + (1 - w) * nb``; w and the threshold chosen on validation.

Everything is deterministic: the same inputs always give the same outputs (unit-tested).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

RULES = ("or", "max", "weighted")


@dataclass(frozen=True)
class EmpiricalCdf:
    """Rank normaliser fitted on validation scores (labels are not used)."""

    sorted_scores: np.ndarray = field(repr=False)

    @classmethod
    def fit(cls, scores: np.ndarray) -> EmpiricalCdf:
        s = np.sort(np.asarray(scores, dtype=np.float64))
        if len(s) == 0:
            raise ValueError("cannot fit a normaliser on zero scores")
        return cls(s)

    def __call__(self, scores: np.ndarray) -> np.ndarray:
        s = np.asarray(scores, dtype=np.float64)
        return np.searchsorted(self.sorted_scores, s, side="right") / len(self.sorted_scores)

    def to_list(self) -> list[float]:
        return self.sorted_scores.tolist()


@dataclass(frozen=True)
class FusionRule:
    """A frozen fusion rule: which rule, its weight, each model's own threshold, the cut-off."""

    rule: str
    threshold_a: float  # model A's own validation threshold (used by "or")
    threshold_b: float
    weight: float = 0.5  # weight of model A (used by "weighted")
    cutoff: float = 1.0  # decision: fused score >= cutoff

    def __post_init__(self) -> None:
        if self.rule not in RULES:
            raise ValueError(f"unknown rule {self.rule!r}; expected one of {RULES}")
        if not 0.0 <= self.weight <= 1.0:
            raise ValueError("weight must be in [0, 1]")


def fuse(
    rule: FusionRule,
    a: np.ndarray,
    b: np.ndarray,
    cdf_a: EmpiricalCdf,
    cdf_b: EmpiricalCdf,
) -> np.ndarray:
    """Fused score for raw scores ``a`` (model A) and ``b`` (model B) of the same sessions."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"score arrays differ in shape: {a.shape} vs {b.shape}")
    na, nb = cdf_a(a), cdf_b(b)
    if rule.rule == "or":
        return np.maximum((a >= rule.threshold_a) + na, (b >= rule.threshold_b) + nb)
    if rule.rule == "max":
        return np.maximum(na, nb)
    return rule.weight * na + (1.0 - rule.weight) * nb


def decide(rule: FusionRule, fused: np.ndarray) -> np.ndarray:
    return np.asarray(fused) >= rule.cutoff
