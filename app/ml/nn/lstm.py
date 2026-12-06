"""DeepLog-style next-template LSTM (H1-H3).

Vocabulary (H1 step 2): index 0 = PAD, 1 = UNK, known templates 2..V+1. The feature step (E2)
already maps templates to 0 = UNK, 1..V-1 = train vocabulary, so ``to_lstm_ids`` adds 1:
size = training vocabulary + PAD + UNK.

Windows (H1 step 1, documented rule): for every position i of a session (i = 0..L-1) the input is
the h events BEFORE i, left-padded with PAD when fewer exist, and the target is event i. So a
session of length L yields exactly L windows, sessions shorter than h are still scored, the first
event is predicted from an all-PAD window, and no window ever crosses a session boundary.

Training data (H1 step 3): windows of NORMAL training sessions only. HDFS sessions repeat heavily,
so identical (window, target) pairs are merged and weighted by their count: the weighted loss is
exactly the loss over all windows, at a fraction of the CPU cost.

Detection (H3): a session is anomalous if at some position the true next template is not among
the model's top-g predictions. Its anomaly score is the worst (largest) rank of a true next
template over the session, so "flag if score > g" is exactly the top-g rule, and the same score
gives a PR curve. Variant: flag if the number of misses >= k.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch
from torch import nn

PAD, UNK = 0, 1


def to_lstm_ids(feature_ids: np.ndarray) -> np.ndarray:
    """Feature vocabulary (0 = UNK, 1..) -> LSTM vocabulary (0 = PAD, 1 = UNK, 2..)."""
    return feature_ids.astype(np.int64) + 1


def windows_for_session(seq: np.ndarray, h: int) -> tuple[np.ndarray, np.ndarray]:
    """All (window, target) pairs of one session: L windows of length h (left-padded)."""
    n = len(seq)
    padded = np.concatenate([np.full(h, PAD, dtype=np.int64), seq.astype(np.int64)])
    idx = np.arange(n)[:, None] + np.arange(h)[None, :]  # rows: padded[i : i + h]
    return padded[idx], seq.astype(np.int64)


def session_windows(
    events: np.ndarray, offsets: np.ndarray, h: int, sessions: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Windows of many sessions: (X (M, h), y (M,), session_index (M,))."""
    which = np.arange(len(offsets) - 1) if sessions is None else sessions
    xs, ys, owner = [], [], []
    for s in which:
        seq = events[offsets[s] : offsets[s + 1]]
        if len(seq) == 0:
            continue
        x, y = windows_for_session(seq, h)
        xs.append(x)
        ys.append(y)
        owner.append(np.full(len(y), s, dtype=np.int64))
    if not xs:
        return np.zeros((0, h), np.int64), np.zeros(0, np.int64), np.zeros(0, np.int64)
    return np.concatenate(xs), np.concatenate(ys), np.concatenate(owner)


def dedupe(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Unique (window, target) rows, their counts, and the inverse map row -> unique index."""
    rows = np.concatenate([x, y[:, None]], axis=1)
    uniq, inverse, counts = np.unique(rows, axis=0, return_inverse=True, return_counts=True)
    return uniq[:, :-1], uniq[:, -1], counts, inverse.ravel()


class WindowDataset(torch.utils.data.Dataset):
    """(window, next_id, weight) triples; weight = how many identical windows were merged."""

    def __init__(self, x: np.ndarray, y: np.ndarray, weights: np.ndarray | None = None) -> None:
        self.x = torch.from_numpy(np.ascontiguousarray(x, dtype=np.int64))
        self.y = torch.from_numpy(np.ascontiguousarray(y, dtype=np.int64))
        w = np.ones(len(y)) if weights is None else weights
        self.w = torch.from_numpy(np.asarray(w, dtype=np.float32))

    @classmethod
    def from_sessions(
        cls, events: np.ndarray, offsets: np.ndarray, h: int, sessions: np.ndarray
    ) -> WindowDataset:
        x, y, _ = session_windows(events, offsets, h, sessions)
        ux, uy, counts, _ = dedupe(x, y)
        return cls(ux, uy, counts)

    def __len__(self) -> int:
        return len(self.y)

    def __getitem__(self, i: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        return self.x[i], self.y[i], self.w[i]


class NextTemplateLSTM(nn.Module):
    """Embedding -> LSTM -> Linear over the vocabulary (logits for the next template)."""

    def __init__(self, vocab: int, emb: int = 32, hidden: int = 64, layers: int = 2) -> None:
        super().__init__()
        self.embed = nn.Embedding(vocab, emb, padding_idx=PAD)  # PAD embeds to a zero vector
        self.lstm = nn.LSTM(emb, hidden, num_layers=layers, batch_first=True)
        self.out = nn.Linear(hidden, vocab)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x (B, h) -> embed (B, h, emb) -> LSTM outputs (B, h, hidden) -> last step (B, hidden)
        # -> logits (B, vocab). A fresh zero hidden state per window: no state leaks between
        # unrelated windows.
        out, _ = self.lstm(self.embed(x))
        return self.out(out[:, -1, :])


@torch.no_grad()
def target_ranks(model: nn.Module, x: np.ndarray, y: np.ndarray, batch: int = 4096) -> np.ndarray:
    """1-based rank of the true target in the model's prediction (1 = top prediction)."""
    model.eval()
    ranks = np.empty(len(y), dtype=np.int64)
    for s in range(0, len(y), batch):
        logits = model(torch.from_numpy(x[s : s + batch]))
        true = logits.gather(1, torch.from_numpy(y[s : s + batch])[:, None])
        ranks[s : s + batch] = (logits > true).sum(dim=1).numpy() + 1
    return ranks


@dataclass
class SessionScores:
    worst_rank: np.ndarray  # per session: max rank of a true next template (anomaly score)
    ranks_by_window: np.ndarray  # per window
    owner: np.ndarray  # per window: session index

    def misses(self, g: int) -> np.ndarray:
        """Per session: number of positions whose true next template is outside the top g."""
        return np.bincount(
            self.owner, weights=(self.ranks_by_window > g), minlength=len(self.worst_rank)
        ).astype(np.int64)

    def flagged(self, g: int, k: int = 1) -> np.ndarray:
        return self.misses(g) >= k


def score_sessions(
    model: nn.Module, events: np.ndarray, offsets: np.ndarray, h: int
) -> SessionScores:
    """Rank every window once (deduplicated), then take the worst rank per session."""
    x, y, owner = session_windows(events, offsets, h)
    ux, uy, _, inverse = dedupe(x, y)
    ranks = target_ranks(model, ux, uy)[inverse]
    worst = np.zeros(len(offsets) - 1, dtype=np.int64)
    np.maximum.at(worst, owner, ranks)
    return SessionScores(worst, ranks, owner)
