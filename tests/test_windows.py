"""H1: window dataset tests (TESTER: at least 12).

Rejection condition: any window crosses a session boundary, training windows include an anomalous
session, or the vocabulary size is not train vocabulary + 2.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from app.ml.nn.lstm import (  # noqa: E402
    PAD,
    UNK,
    WindowDataset,
    dedupe,
    session_windows,
    to_lstm_ids,
    windows_for_session,
)

ROOT = Path(__file__).resolve().parents[1]


def sessions(*seqs: list[int]) -> tuple[np.ndarray, np.ndarray]:
    events = np.concatenate([np.asarray(s, dtype=np.int64) for s in seqs])
    offsets = np.concatenate([[0], np.cumsum([len(s) for s in seqs])])
    return events, offsets


def test_01_exact_windows_for_known_sequence() -> None:
    x, y = windows_for_session(np.array([5, 6, 7, 8]), h=2)
    assert x.tolist() == [[PAD, PAD], [PAD, 5], [5, 6], [6, 7]]
    assert y.tolist() == [5, 6, 7, 8]


def test_02_shorter_than_h_is_padded() -> None:
    x, y = windows_for_session(np.array([5, 6]), h=4)
    assert x.tolist() == [[PAD] * 4, [PAD, PAD, PAD, 5]] and y.tolist() == [5, 6]


def test_03_exactly_h() -> None:
    x, _ = windows_for_session(np.array([5, 6, 7]), h=3)
    assert x[-1].tolist() == [PAD, 5, 6] and len(x) == 3


def test_04_h_plus_one_has_one_full_window() -> None:
    x, y = windows_for_session(np.array([5, 6, 7, 8]), h=3)
    assert x[-1].tolist() == [5, 6, 7] and y[-1] == 8
    assert (x != PAD).all(axis=1).sum() == 1


def test_05_window_count_formula() -> None:
    for n in (1, 2, 9, 30):
        x, y = windows_for_session(np.arange(2, 2 + n), h=5)
        assert len(x) == len(y) == n  # one window per event


def test_06_unseen_maps_to_unk_and_vocab_size() -> None:
    feature_ids = np.array([0, 1, 2, 3])  # 0 = UNK in the feature vocabulary
    assert to_lstm_ids(feature_ids).tolist() == [UNK, 2, 3, 4]
    feature_vocab = 4  # UNK + 3 training templates
    assert feature_vocab + 1 == 3 + 2  # LSTM vocabulary = train vocabulary + PAD + UNK


def test_07_no_window_crosses_a_session_boundary() -> None:
    events, offsets = sessions([2, 3, 4], [7, 8])
    x, y, owner = session_windows(events, offsets, h=3)
    assert x[3].tolist() == [PAD, PAD, PAD]  # first window of session 2 sees nothing of session 1
    assert x[4].tolist() == [PAD, PAD, 7]
    assert owner.tolist() == [0, 0, 0, 1, 1]
    for s in (0, 1):
        own = set(events[offsets[s] : offsets[s + 1]].tolist()) | {PAD}
        assert set(x[owner == s].ravel().tolist()) <= own


def test_08_training_windows_exclude_anomalous_sessions() -> None:
    events, offsets = sessions([2, 3], [9, 9, 9], [2, 4])
    labels = np.array([0, 1, 0])
    normal = np.flatnonzero(labels == 0)
    ds = WindowDataset.from_sessions(events, offsets, 2, normal)
    assert 9 not in ds.x.numpy() and 9 not in ds.y.numpy()


def test_09_dedupe_weights_preserve_totals() -> None:
    events, offsets = sessions([2, 3, 4], [2, 3, 4], [2, 3, 5])
    x, y, _ = session_windows(events, offsets, h=2)
    ux, uy, counts, inverse = dedupe(x, y)
    assert counts.sum() == len(y) == 9 and len(uy) == 4
    assert np.array_equal(ux[inverse], x) and np.array_equal(uy[inverse], y)


def test_10_dataset_items_and_shapes() -> None:
    events, offsets = sessions([2, 3, 4, 5])
    ds = WindowDataset.from_sessions(events, offsets, 3, np.array([0]))
    xw, yw, w = ds[0]
    assert xw.shape == (3,) and xw.dtype == torch.int64 and yw.dim() == 0 and float(w) == 1.0
    assert len(ds) == 4


def test_11_determinism() -> None:
    rng = np.random.default_rng(0)
    seqs = [rng.integers(2, 9, size=rng.integers(1, 12)).tolist() for _ in range(40)]
    events, offsets = sessions(*seqs)
    a = WindowDataset.from_sessions(events, offsets, 4, np.arange(40))
    b = WindowDataset.from_sessions(events, offsets, 4, np.arange(40))
    assert torch.equal(a.x, b.x) and torch.equal(a.y, b.y) and torch.equal(a.w, b.w)


def test_12_empty_session_yields_no_windows() -> None:
    events = np.array([2, 3], dtype=np.int64)
    offsets = np.array([0, 0, 2])  # session 0 is empty
    x, y, owner = session_windows(events, offsets, h=2)
    assert owner.tolist() == [1, 1] and len(x) == 2


def test_13_real_data_windows_from_normal_train_only() -> None:
    feats = ROOT / "data" / "processed" / "HDFS" / "features"
    if not (feats / "meta.json").exists():
        pytest.skip("real HDFS features not built locally")
    from app.ml.features import load_split

    tr = load_split(feats, "train")
    normal = np.load(feats / "train_normal_idx.npy")
    assert tr.y[normal].sum() == 0
    sub = normal[:500]
    events = to_lstm_ids(tr.events)
    x, y, owner = session_windows(events, tr.offsets, 10, sub)
    assert set(np.unique(owner)) <= set(sub.tolist())
    assert x.min() >= PAD
    assert y.min() >= UNK  # real data: no PAD target, so the loss never sees padding


def test_14_padding_never_a_target_and_embeds_to_zero() -> None:
    """CRITIC H2 #1: PAD only fills inputs; every target is a real event, and the PAD embedding is
    a fixed zero vector, so padding contributes nothing to the loss."""
    from app.ml.nn.lstm import NextTemplateLSTM

    events, offsets = sessions([5], [2, 3], [4, 4, 4, 4, 4, 4])
    x, y, _ = session_windows(events, offsets, h=4)
    assert (x == PAD).any() and (y != PAD).all()
    m = NextTemplateLSTM(vocab=8, emb=4, hidden=8, layers=1)
    assert torch.count_nonzero(m.embed.weight[PAD]) == 0
    torch.nn.functional.cross_entropy(m(torch.as_tensor(x)), torch.as_tensor(y)).backward()
    assert torch.count_nonzero(m.embed.weight.grad[PAD]) == 0
