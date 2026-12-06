"""Grouping accuracy for log parsers (D2).

Definition (as in the LogHub / Zhu et al. benchmark): a message is parsed correctly only if the
set of messages in its *predicted* cluster is exactly the set of messages that share its
*ground-truth* template. Grouping accuracy is the fraction of messages parsed correctly.

Equivalently: a predicted cluster counts (with all its messages) only if every message in it has
the same true template t AND it contains every message of t. Splitting a true group or merging two
groups makes all messages involved count as wrong.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Hashable, Sequence


def grouping_accuracy(truth: Sequence[Hashable], predicted: Sequence[Hashable]) -> float:
    if len(truth) != len(predicted):
        raise ValueError(f"length mismatch: {len(truth)} truth vs {len(predicted)} predicted")
    if not truth:
        raise ValueError("grouping accuracy is undefined for empty input")

    truth_sizes = Counter(truth)
    members: dict[Hashable, list[Hashable]] = defaultdict(list)
    for t, p in zip(truth, predicted, strict=True):
        members[p].append(t)

    correct = 0
    for true_labels in members.values():
        labels = set(true_labels)
        if len(labels) == 1:
            (t,) = labels
            if truth_sizes[t] == len(true_labels):
                correct += len(true_labels)
    return correct / len(truth)
