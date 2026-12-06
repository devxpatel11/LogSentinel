"""E2: leakage tests (TESTER). Run on a synthetic set (always, also in CI) and on the real processed
data in data/processed/<DS>/features when it exists locally.

| ID  | Requirement                                              | Test                                |
|-----|----------------------------------------------------------|-------------------------------------|
| L01 | max(train.start) < min(val.start) < min(test.start)      | test_time_order                     |
| L02 | no session in two splits                                 | test_no_session_in_two_splits       |
| L03 | no vocabulary entry first seen after the train cut       | test_vocabulary_from_train_only     |
| L04 | unseen templates map to UNK (0)                          | test_unseen_maps_to_unk             |
| L05 | normal-only subset has zero anomalies                    | test_normal_subset_has_no_anomalies |
| L06 | split sizes sum to the total                             | test_split_sizes_sum                |
| L07 | equal start times never straddle a cut                   | test_ties_stay_together             |
| L08 | count matrix row sums == session lengths                 | test_counts_match_lengths           |

Rejection condition: any L01-L06 failure on the real data means results of Weeks 5-8 are invalid.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.ml.features import UNK, Vocabulary, build, chronological_cuts, load_meta, load_split
from app.ml.sessions import SessionSet

ROOT = Path(__file__).resolve().parents[1]


def synthetic(n: int = 500, seed: int = 0) -> SessionSet:
    rng = np.random.default_rng(seed)
    start = np.sort(rng.integers(1_000_000, 1_000_000 + n // 2, size=n))  # many ties
    seqs, labels = [], []
    for i in range(n):
        base = [1, 2, 3, 2, 4] if i < n * 0.6 else [1, 2, 3, 2, 4, 9]  # template 9 appears late
        if rng.random() < 0.05:
            base = base + [7]
            labels.append(1)
        else:
            labels.append(0)
        seqs.append(np.asarray(base[: rng.integers(2, len(base) + 1)], dtype=np.int32))
    perm = rng.permutation(n)  # sessions arrive unordered; the split must sort them
    return SessionSet.from_sequences(
        [f"s{i}" for i in perm],
        list(start[perm]),
        [labels[i] for i in perm],
        [seqs[i] for i in perm],
    )


def feature_dirs(tmp_path_factory) -> list[tuple[str, Path]]:  # type: ignore[no-untyped-def]
    out = tmp_path_factory.mktemp("features")
    build(synthetic(), out)
    dirs = [("synthetic", out)]
    for ds in ("HDFS", "BGL"):
        real = ROOT / "data" / "processed" / ds / "features"
        if (real / "meta.json").exists():
            dirs.append((ds, real))
    return dirs


@pytest.fixture(scope="module")
def dirs(tmp_path_factory) -> list[tuple[str, Path]]:  # type: ignore[no-untyped-def]
    return feature_dirs(tmp_path_factory)


def splits(d: Path):  # type: ignore[no-untyped-def]
    return {name: load_split(d, name) for name in ("train", "val", "test")}


def test_time_order(dirs) -> None:  # type: ignore[no-untyped-def]
    for name, d in dirs:
        s = splits(d)
        assert s["train"].start.max() < s["val"].start.min(), name
        assert s["val"].start.max() < s["test"].start.min(), name


def test_no_session_in_two_splits(dirs) -> None:  # type: ignore[no-untyped-def]
    for name, d in dirs:
        s = splits(d)
        keys = [set(s[k].keys.tolist()) for k in ("train", "val", "test")]
        assert not (keys[0] & keys[1]) and not (keys[0] & keys[2]) and not (keys[1] & keys[2]), name


def test_vocabulary_from_train_only(dirs) -> None:  # type: ignore[no-untyped-def]
    for name, d in dirs:
        meta, s = load_meta(d), splits(d)
        # every vocabulary column (1..V-1) occurs in train; train itself never needs UNK
        used = set(np.unique(s["train"].events).tolist())
        assert used == set(range(1, meta["vocabulary_size"])), name
        assert meta["splits"]["train"]["unk_events"] == 0, name


def test_unseen_maps_to_unk() -> None:
    vocab = Vocabulary([1, 2, 3])
    assert vocab.map(np.array([1, 3, 9, 2, 1000], dtype=np.int32)).tolist() == [1, 3, UNK, 2, UNK]
    assert len(vocab) == 4


def test_synthetic_late_template_is_unk(tmp_path: Path) -> None:
    meta = build(synthetic(), tmp_path)
    assert 9 not in meta["vocabulary_template_ids"]
    assert meta["splits"]["test"]["unk_events"] > 0


def test_normal_subset_has_no_anomalies(dirs) -> None:  # type: ignore[no-untyped-def]
    for name, d in dirs:
        normal = np.load(d / "train_normal_idx.npy")
        y = load_split(d, "train").y
        assert len(normal) > 0 and y[normal].sum() == 0, name
        assert len(normal) == int((y == 0).sum()), name


def test_split_sizes_sum(dirs) -> None:  # type: ignore[no-untyped-def]
    for name, d in dirs:
        meta, s = load_meta(d), splits(d)
        assert sum(len(s[k].y) for k in s) == meta["total_sessions"], name
        sessions_npz = d.parent / "sessions.npz"
        if name != "synthetic" and sessions_npz.exists():
            assert meta["total_sessions"] == len(SessionSet.load(sessions_npz)), name


def test_ties_stay_together() -> None:
    start = np.array([5, 1, 1, 2, 2, 2, 3, 3, 4, 4])
    order, c1, c2 = chronological_cuts(start)
    s = start[order]
    assert s[c1 - 1] < s[c1] and s[c2 - 1] < s[c2]


def test_counts_match_lengths(dirs) -> None:  # type: ignore[no-untyped-def]
    for name, d in dirs:
        for split in splits(d).values():
            assert np.array_equal(
                np.asarray(split.x.sum(axis=1)).ravel().astype(np.int64), np.diff(split.offsets)
            ), name


def test_real_meta_records_cut_times() -> None:
    for ds in ("HDFS", "BGL"):
        p = ROOT / "data" / "processed" / ds / "features" / "meta.json"
        if p.exists():
            meta = json.loads(p.read_text(encoding="utf-8"))
            assert meta["cut_times"]["val_from"] < meta["cut_times"]["test_from"]
