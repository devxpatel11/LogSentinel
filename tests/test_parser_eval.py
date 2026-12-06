"""D2: grouping-accuracy metric, validated on a hand-computed toy example (TESTER, D2).

Toy example (6 messages):

    msg  true template  predicted cluster
    m0   A              1
    m1   A              1      cluster 1 = {m0, m1} = all of A        -> both correct
    m2   B              2
    m3   B              2
    m4   C              2      cluster 2 = {m2, m3, m4} mixes B and C -> all three wrong
    m5   C              3      cluster 3 = {m5}, but C = {m4, m5}      -> wrong (split)

    grouping accuracy = 2 correct / 6 messages = 1/3

Rejection condition: the metric does not return exactly 1/3 here, or rewards over-merging or
over-splitting (the two degenerate edge cases below).
"""

from __future__ import annotations

import pytest

from app.ml.parse_eval import grouping_accuracy

TRUTH = ["A", "A", "B", "B", "C", "C"]
PRED = [1, 1, 2, 2, 2, 3]


def test_toy_example_hand_computed() -> None:
    assert grouping_accuracy(TRUTH, PRED) == pytest.approx(1 / 3)


def test_perfect_parse_with_different_ids() -> None:
    assert grouping_accuracy(TRUTH, [9, 9, 7, 7, 5, 5]) == 1.0


def test_one_cluster_for_everything() -> None:
    # Over-merging: one predicted cluster holds A, B and C -> nothing is correct.
    assert grouping_accuracy(TRUTH, [0] * 6) == 0.0


def test_one_cluster_per_line() -> None:
    # Over-splitting: every true group of size 2 is split -> nothing correct.
    assert grouping_accuracy(TRUTH, list(range(6))) == 0.0


def test_singleton_true_group_can_be_correct_when_split() -> None:
    assert grouping_accuracy(["A", "B"], [1, 2]) == 1.0


def test_one_cluster_correct_when_only_one_template() -> None:
    assert grouping_accuracy(["A"] * 4, [0] * 4) == 1.0


def test_empty_input_rejected() -> None:
    with pytest.raises(ValueError):
        grouping_accuracy([], [])


def test_length_mismatch_rejected() -> None:
    with pytest.raises(ValueError):
        grouping_accuracy(["A"], [1, 2])


def test_order_does_not_matter() -> None:
    pairs = list(zip(TRUTH, PRED, strict=True))[::-1]
    t, p = zip(*pairs, strict=True)
    assert grouping_accuracy(t, p) == pytest.approx(1 / 3)
