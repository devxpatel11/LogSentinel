"""H3: detector acceptance tests (TESTER).

A tiny LSTM is trained on a deterministic "normal" grammar (2 3 4 5 repeated, or 2 3 6 5); it must
flag an unseen sequence, not flag a normal one, handle sessions shorter than the window, and be
deterministic. Rejection condition (H3): the real detector does not beat the best baseline AND the
model card cannot explain why.
"""

from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from app.ml.nn.lstm import NextTemplateLSTM, WindowDataset, score_sessions  # noqa: E402

H = 3


def sessions(*seqs: list[int]) -> tuple[np.ndarray, np.ndarray]:
    events = np.concatenate([np.asarray(s, dtype=np.int64) for s in seqs])
    offsets = np.concatenate([[0], np.cumsum([len(s) for s in seqs])])
    return events, offsets


@pytest.fixture(scope="module")
def model() -> NextTemplateLSTM:
    torch.manual_seed(0)
    normal = [[2, 3, 4, 5] * 3, [2, 3, 6, 5] * 3, [2, 3, 4, 5, 2, 3, 6, 5]]
    events, offsets = sessions(*normal)
    ds = WindowDataset.from_sessions(events, offsets, H, np.arange(len(normal)))
    m = NextTemplateLSTM(vocab=10, emb=8, hidden=32, layers=1)
    opt = torch.optim.Adam(m.parameters(), lr=0.02)
    for _ in range(300):
        opt.zero_grad()
        loss = (torch.nn.functional.cross_entropy(m(ds.x), ds.y, reduction="none") * ds.w).sum()
        (loss / ds.w.sum()).backward()
        opt.step()
    return m


def test_normal_session_not_flagged(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3, 4, 5, 2, 3, 6, 5])
    assert not score_sessions(model, events, offsets, H).flagged(g=2)[0]


def test_unseen_sequence_flagged(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3, 4, 5, 9, 9, 7])  # 9 and 7 never follow in training
    s = score_sessions(model, events, offsets, H)
    assert s.flagged(g=2)[0] and s.worst_rank[0] > 2


def test_session_shorter_than_window(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3], [7])
    s = score_sessions(model, events, offsets, H)
    assert s.worst_rank.shape == (2,)
    assert not s.flagged(g=2)[0] and s.flagged(g=2)[1]  # "7" can never be a first event


def test_misses_threshold_k(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3, 4, 5, 9, 2, 3, 4])
    s = score_sessions(model, events, offsets, H)
    assert s.misses(2)[0] >= 1
    assert s.flagged(2, k=1)[0] and not s.flagged(2, k=s.misses(2)[0] + 1)[0]


def test_deterministic(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3, 4, 5], [2, 3, 9])
    a = score_sessions(model, events, offsets, H).worst_rank
    b = score_sessions(model, events, offsets, H).worst_rank
    assert np.array_equal(a, b)


def test_score_orders_by_worst_rank(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3, 4, 5], [2, 3, 4, 9], [9, 8, 7, 6])
    w = score_sessions(model, events, offsets, H).worst_rank
    assert w[0] < w[1] <= w[2]


@pytest.mark.xfail(
    strict=True,
    reason="known limit (docs/LSTM.md, H4): no end-of-session token, so a session that stops "
    "early produces no wrong NEXT key. On HDFS every session of <= 3 events is anomalous "
    "(allocate + receive, then abandoned) and all 439 val / 463 of 466 test misses are this "
    "case. Remove the xfail when an EOS token is added.",
)
def test_truncated_normal_prefix_is_flagged(model) -> None:  # type: ignore[no-untyped-def]
    events, offsets = sessions([2, 3])  # a normal start that never finishes
    assert score_sessions(model, events, offsets, H).flagged(g=2)[0]
