"""I1: the fusion rule is a pure function with known inputs and known outputs."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.fusion import EmpiricalCdf, FusionRule, decide, fuse

VAL_A = np.array([0.1, 0.2, 0.3, 0.4])  # model A validation scores
VAL_B = np.array([1.0, 2.0, 3.0, 4.0])  # model B: a different scale entirely


def cdfs() -> tuple[EmpiricalCdf, EmpiricalCdf]:
    return EmpiricalCdf.fit(VAL_A), EmpiricalCdf.fit(VAL_B)


def test_cdf_known_values() -> None:
    ca, _ = cdfs()
    assert ca(np.array([0.0, 0.1, 0.25, 0.4, 9.0])).tolist() == [0.0, 0.25, 0.5, 1.0, 1.0]


def test_cdf_makes_scales_comparable() -> None:
    ca, cb = cdfs()
    assert np.array_equal(ca(VAL_A), cb(VAL_B))  # same rank -> same normalised value


def test_or_rule_matches_the_or_of_both_thresholds() -> None:
    ca, cb = cdfs()
    rule = FusionRule("or", threshold_a=0.35, threshold_b=3.5)
    a = np.array([0.1, 0.4, 0.1, 0.4])
    b = np.array([1.0, 1.0, 4.0, 4.0])
    assert decide(rule, fuse(rule, a, b, ca, cb)).tolist() == [False, True, True, True]


def test_or_rule_never_fires_below_both_thresholds() -> None:
    ca, cb = cdfs()
    rule = FusionRule("or", threshold_a=0.35, threshold_b=3.5)
    a = np.linspace(0, 0.34, 50)
    b = np.linspace(0, 3.49, 50)
    assert not decide(rule, fuse(rule, a, b, ca, cb)).any()


def test_max_rule_known_output() -> None:
    ca, cb = cdfs()
    rule = FusionRule("max", 0, 0, cutoff=0.75)
    fused = fuse(rule, np.array([0.1, 0.3]), np.array([3.0, 1.0]), ca, cb)
    assert fused.tolist() == [0.75, 0.75]
    assert decide(rule, fused).tolist() == [True, True]


def test_weighted_rule_known_output() -> None:
    ca, cb = cdfs()
    rule = FusionRule("weighted", 0, 0, weight=0.25, cutoff=0.5)
    fused = fuse(rule, np.array([0.4]), np.array([1.0]), ca, cb)  # na = 1.0, nb = 0.25
    assert fused.tolist() == [pytest.approx(0.25 * 1.0 + 0.75 * 0.25)]
    assert decide(rule, fused).tolist() == [False]


def test_deterministic() -> None:
    ca, cb = cdfs()
    rng = np.random.default_rng(0)
    a, b = rng.random(100), rng.random(100) * 5
    for name in ("or", "max", "weighted"):
        rule = FusionRule(name, 0.3, 2.0, weight=0.5, cutoff=0.6)
        assert np.array_equal(fuse(rule, a, b, ca, cb), fuse(rule, a, b, ca, cb))


def test_invalid_inputs_rejected() -> None:
    ca, cb = cdfs()
    with pytest.raises(ValueError):
        FusionRule("average", 0, 0)
    with pytest.raises(ValueError):
        FusionRule("weighted", 0, 0, weight=1.5)
    with pytest.raises(ValueError):
        fuse(FusionRule("max", 0, 0), np.zeros(3), np.zeros(4), ca, cb)
    with pytest.raises(ValueError):
        EmpiricalCdf.fit(np.array([]))
