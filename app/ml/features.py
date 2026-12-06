"""Feature matrices and leak-free chronological splits (E2).

Rules that prevent leakage (each one is a test in tests/test_split_leakage.py):

1. Split by TIME, not at random: sessions sorted by start time; first 60% train, next 20%
   validation, last 20% test. A cut never falls between two sessions with the same start second,
   so ``max(train.start) < min(val.start) <= max(val.start) < min(test.start)`` holds strictly.
2. The vocabulary (template id -> column) comes from the TRAIN split only. Templates first seen
   later map to column 0 = UNK, exactly what a deployed model would face.
3. The normal-only training subset (for unsupervised models) is taken from train only.

Count vectors: CSR matrix, row = session, column = vocabulary index, value = how often the template
occurs in the session. Sequences: the same events mapped through the vocabulary (UNK = 0).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from scipy import sparse

from app.ml.sessions import SessionSet

UNK = 0
SPLITS = ("train", "val", "test")


def chronological_cuts(start: np.ndarray, fractions=(0.6, 0.2)) -> tuple[np.ndarray, int, int]:
    """Return (order, cut1, cut2): sessions order[:cut1] train, [cut1:cut2] val, [cut2:] test.

    Cuts move forward past ties so equal start times never straddle two splits.
    """
    order = np.argsort(start, kind="stable")
    s = start[order]
    n = len(s)

    def cut_at(k: int) -> int:
        k = min(max(k, 1), n - 1)
        while k < n and s[k] == s[k - 1]:
            k += 1
        return k

    c1 = cut_at(int(round(n * fractions[0])))
    c2 = cut_at(max(int(round(n * (fractions[0] + fractions[1]))), c1 + 1))
    if not (0 < c1 < c2 < n):
        raise ValueError("not enough distinct start times for a 3-way chronological split")
    return order, c1, c2


@dataclass
class Vocabulary:
    template_ids: list[int]  # column i+1 <-> template_ids[i]; column 0 = UNK

    @classmethod
    def fit(cls, train: SessionSet) -> Vocabulary:
        return cls(sorted(int(t) for t in np.unique(train.events)))

    def __len__(self) -> int:
        return len(self.template_ids) + 1  # + UNK

    def lookup(self) -> np.ndarray:
        """Dense map template id -> column (0 for unseen)."""
        size = max(self.template_ids, default=0) + 1
        table = np.zeros(size, dtype=np.int32)
        table[np.asarray(self.template_ids, dtype=np.int64)] = np.arange(
            1, len(self.template_ids) + 1, dtype=np.int32
        )
        return table

    def map(self, events: np.ndarray) -> np.ndarray:
        table = self.lookup()
        out = np.zeros(len(events), dtype=np.int32)
        known = events < len(table)
        out[known] = table[events[known]]
        return out


def count_matrix(sessions: SessionSet, vocab: Vocabulary) -> sparse.csr_matrix:
    cols = vocab.map(sessions.events)
    rows = np.repeat(np.arange(len(sessions)), sessions.lengths())
    data = np.ones(len(cols), dtype=np.float32)
    m = sparse.csr_matrix((data, (rows, cols)), shape=(len(sessions), len(vocab)))
    m.sum_duplicates()
    return m


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), UTC).isoformat()


def build(sessions: SessionSet, out: Path, seed: int = 42) -> dict:
    """Split, fit vocabulary on train, write matrices/sequences/metadata. Returns the metadata."""
    order, c1, c2 = chronological_cuts(sessions.start)
    idx = {"train": order[:c1], "val": order[c1:c2], "test": order[c2:]}
    parts = {name: sessions.subset(ix) for name, ix in idx.items()}
    vocab = Vocabulary.fit(parts["train"])

    out.mkdir(parents=True, exist_ok=True)
    meta: dict = {
        "seed": seed,  # no randomness is used in the split; recorded for later model steps
        "split": "chronological 60/20/20 by session start time (ties kept together)",
        "cut_times": {
            "val_from": _iso(sessions.start[order[c1]]),
            "test_from": _iso(sessions.start[order[c2]]),
        },
        "vocabulary_size": len(vocab),
        "vocabulary_template_ids": vocab.template_ids,
        "unk_index": UNK,
        "splits": {},
    }
    for name, part in parts.items():
        x = count_matrix(part, vocab)
        sparse.save_npz(out / f"{name}_counts.npz", x)
        mapped = vocab.map(part.events)
        np.savez_compressed(
            out / f"{name}_seq.npz", events=mapped, offsets=part.offsets, label=part.label,
            start=part.start, keys=part.keys,
        )  # fmt: skip
        meta["splits"][name] = {
            "sessions": len(part),
            "anomalous": int(part.label.sum()),
            "anomaly_rate": round(float(part.label.mean()), 5),
            "first_start": _iso(part.start.min()),
            "last_start": _iso(part.start.max()),
            "events": int(part.offsets[-1]),
            "unk_events": int((mapped == UNK).sum()),
        }
    normal = np.flatnonzero(parts["train"].label == 0)
    np.save(out / "train_normal_idx.npy", normal)
    meta["train_normal_sessions"] = len(normal)
    meta["total_sessions"] = len(sessions)
    meta["built"] = datetime.now(UTC).isoformat(timespec="seconds")
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


@dataclass
class Split:
    x: sparse.csr_matrix
    y: np.ndarray
    events: np.ndarray
    offsets: np.ndarray
    start: np.ndarray
    keys: np.ndarray

    def sequence(self, i: int) -> np.ndarray:
        return self.events[self.offsets[i] : self.offsets[i + 1]]


def load_split(features_dir: Path, name: str) -> Split:
    x = sparse.load_npz(features_dir / f"{name}_counts.npz").tocsr()
    with np.load(features_dir / f"{name}_seq.npz", allow_pickle=False) as z:
        return Split(x, z["label"], z["events"], z["offsets"], z["start"], z["keys"])


def load_meta(features_dir: Path) -> dict:
    return json.loads((features_dir / "meta.json").read_text(encoding="utf-8"))
