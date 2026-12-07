"""Model serving inside the worker (I2): frozen featuriser, versioned artefacts, in-memory cache.

Pipeline for a session (all events of one HDFS block, in log order):

1. ``split_line`` strips the log header exactly as offline (``app/ml/logformat.py``).
2. ``TemplateMatcher`` maps each message to a column of the FROZEN training vocabulary: the message
   is masked with the same masks as the parser, then compared token by token with every training
   template of the same length (``<*>`` matches any one token, which is Drain's own rule); the
   most specific match wins, no match -> column 0 (UNK). The online parser's template IDs are NOT
   used for scoring: they depend on what the worker has parsed so far, while a served model must
   see exactly the features it was trained on.
3. A model artefact scores the session: logistic regression on the count vector, the LSTM on the
   sequence (worst rank of a true next key).

Security: artefacts are joblib/pickle (scikit-learn) and torch files, and unpickling runs code.
They are loaded ONLY from ``MODEL_DIR`` (files this project created with
``ml/training/export_models.py``), and the SHA-256 recorded in ``model_versions`` is checked before
loading, so a swapped file is refused. See docs/SECURITY.md ("Model artefacts").
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.ml.logformat import split_line
from app.ml.masking import MASKS

_MASKS = [(re.compile(rx), f"<{name}>") for name, rx in MASKS]


def mask(content: str) -> str:
    """The parser's masking (drain3 applies the same regexes in the same order)."""
    for rx, repl in _MASKS:
        content = rx.sub(repl, content)
    return content


class TemplateMatcher:
    """Deterministic message -> vocabulary column, given the training templates (column 1..n)."""

    def __init__(self, templates: list[str]) -> None:
        self.templates = list(templates)
        by_len: dict[int, list[tuple[int, tuple[str, ...], int]]] = {}
        for col, text in enumerate(self.templates, start=1):
            toks = tuple(text.split())
            wild = sum(t == "<*>" for t in toks)
            by_len.setdefault(len(toks), []).append((wild, toks, col))
        for cands in by_len.values():
            cands.sort()  # most specific first (fewest wildcards), then lowest column
        self._by_len = by_len
        self.column = lru_cache(maxsize=200_000)(self._column)

    def _column(self, content: str) -> int:
        toks = mask(content).split()
        for _, tmpl, col in self._by_len.get(len(toks), ()):
            if all(t == "<*>" or t == m for t, m in zip(tmpl, toks, strict=True)):
                return col
        return 0  # UNK


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ArtefactError(RuntimeError):
    """The artefact is missing, outside MODEL_DIR, or its checksum does not match the registry."""


def resolve_artefact(model_dir: Path, rel_path: str, expected_sha256: str) -> Path:
    base = model_dir.resolve()
    path = (base / rel_path).resolve()
    if base not in path.parents:
        raise ArtefactError(f"artefact path escapes MODEL_DIR: {rel_path}")
    weights = path / "model.bin"
    if not weights.is_file():
        raise ArtefactError(f"artefact not found: {weights}")
    actual = file_sha256(weights)
    if actual != expected_sha256:
        raise ArtefactError(f"checksum mismatch for {rel_path}: {actual} != {expected_sha256}")
    return path


@dataclass
class LoadedModel:
    """A scorer for whole sessions. ``kind`` is 'logreg' or 'lstm'."""

    name: str
    version: int
    version_id: int
    kind: str
    meta: dict
    impl: object = field(repr=False)
    matcher: TemplateMatcher = field(repr=False)

    @property
    def threshold(self) -> float:
        return float(self.meta["threshold"])

    def columns(self, lines: list[str]) -> np.ndarray:
        return np.array([self.matcher.column(split_line(x).content) for x in lines], dtype=np.int64)

    def score(self, sessions: list[list[str]]) -> np.ndarray:
        """One anomaly score per session (list of raw lines in log order)."""
        if not sessions:
            return np.zeros(0)
        cols = [self.columns(s) for s in sessions]
        if self.kind == "logreg":
            from scipy import sparse

            n = len(self.matcher.templates) + 1
            rows = np.repeat(np.arange(len(cols)), [len(c) for c in cols])
            data = np.ones(len(rows), dtype=np.float32)
            x = sparse.csr_matrix((data, (rows, np.concatenate(cols))), shape=(len(cols), n))
            x.sum_duplicates()
            return self.impl.predict_proba(x)[:, 1]  # type: ignore[attr-defined]
        from app.ml.nn.lstm import score_sessions, to_lstm_ids

        events = to_lstm_ids(np.concatenate(cols))
        offsets = np.concatenate([[0], np.cumsum([len(c) for c in cols])])
        return score_sessions(self.impl, events, offsets, int(self.meta["h"])).worst_rank.astype(
            float
        )

    def decide(self, scores: np.ndarray) -> np.ndarray:
        return np.asarray(scores) >= self.threshold


def load_artefact(path: Path, name: str, version: int, version_id: int) -> LoadedModel:
    meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    matcher = TemplateMatcher(meta["vocabulary"])
    kind = meta["kind"]
    if kind == "logreg":
        import joblib
        import sklearn

        # A pickled estimator is only guaranteed to load correctly with the scikit-learn version
        # that saved it (scikit-learn model persistence docs); refuse rather than mis-score.
        saved = meta.get("libraries", {}).get("scikit-learn")
        if saved is not None and saved != sklearn.__version__:
            raise ArtefactError(
                f"{name} v{version} was saved with scikit-learn {saved}, "
                f"this process has {sklearn.__version__}; re-export the model"
            )
        impl = joblib.load(path / "model.bin")  # trusted: checksum verified, project-created
    elif kind == "lstm":
        import torch

        from app.ml.nn.lstm import NextTemplateLSTM

        impl = NextTemplateLSTM(meta["lstm_vocab"], **meta["arch"])
        impl.load_state_dict(torch.load(path / "model.bin", weights_only=True))
        impl.eval()
    else:
        raise ArtefactError(f"unknown model kind {kind!r}")
    return LoadedModel(name, version, version_id, kind, meta, impl, matcher)


class ModelCache:
    """Per-process cache: one loaded model per name, reloaded when the active version changes."""

    def __init__(self, model_dir: Path) -> None:
        self.model_dir = model_dir
        self._models: dict[str, LoadedModel] = {}
        self.loads = 0  # how many artefacts were loaded (tests check the cache works)

    def get(self, row) -> LoadedModel:  # type: ignore[no-untyped-def]
        """``row``: the active model_versions row (id, name, version, path, artefact_sha256)."""
        cached = self._models.get(row.name)
        if cached is not None and cached.version_id == row.id:
            return cached
        path = resolve_artefact(self.model_dir, row.path, row.artefact_sha256)
        model = load_artefact(path, row.name, row.version, row.id)
        self._models[row.name] = model
        self.loads += 1
        return model

    def clear(self) -> None:
        self._models.clear()
