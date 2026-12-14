"""Three ways to rank runbook chunks for a query (L2): TF-IDF, embeddings, hybrid.

Every retriever returns the FULL ranking ``[(chunk_id, similarity), ...]`` best first, so MRR is
computed over all chunks and a cut-off can be applied afterwards. Similarities are cosine values
(TF-IDF vectors and embeddings are both L2-normalised), but on different scales, so each method
gets its own cut-off, chosen on the dev queries.

* ``TfidfRetriever``: scikit-learn TfidfVectorizer over the chunk texts (the lexical baseline).
* ``EmbeddingRetriever``: dot product with stored, normalised embeddings. It ranks exactly like
  pgvector's exact cosine search (``app/rag/store.py``); scripts/eval_retrieval.py checks this,
  and benchmark runs use it so Docker can stay stopped during timed LLM runs.
* ``HybridRetriever``: ``alpha * embedding + (1 - alpha) * tfidf`` with alpha fixed at 0.5 BEFORE
  evaluation (not tuned), so the comparison is not biased toward the hybrid.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from app.rag.corpus import Chunk

Ranking = list[tuple[str, float]]


def _rank(ids: Sequence[str], scores: Sequence[float]) -> Ranking:
    return sorted(zip(ids, (float(s) for s in scores), strict=True), key=lambda x: (-x[1], x[0]))


class TfidfRetriever:
    name = "tfidf"

    def __init__(self, chunks: Sequence[Chunk]) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.ids = [c.id for c in chunks]
        # token_pattern keeps identifiers such as max_connections and pool_pre_ping whole
        self.vec = TfidfVectorizer(sublinear_tf=True, token_pattern=r"(?u)\b\w[\w.]*\w\b|\b\w\b")
        self.matrix = self.vec.fit_transform([c.text for c in chunks])

    def search(self, query: str) -> Ranking:
        q = self.vec.transform([query])
        return _rank(self.ids, (self.matrix @ q.T).toarray().ravel())


class EmbeddingRetriever:
    name = "embedding"

    def __init__(
        self,
        ids: Sequence[str],
        vectors: Sequence[Sequence[float]],
        embed_query: Callable[[str], Sequence[float]],
    ) -> None:
        import numpy as np

        self.ids = list(ids)
        self.matrix = np.asarray(vectors, dtype=float)
        self.embed_query = embed_query

    def search(self, query: str) -> Ranking:
        import numpy as np

        q = np.asarray(self.embed_query(query), dtype=float)
        return _rank(self.ids, self.matrix @ q)

    @classmethod
    def from_index(
        cls, path: Path, embed_query: Callable[[str], Sequence[float]]
    ) -> EmbeddingRetriever:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls([c["id"] for c in data["chunks"]], data["vectors"], embed_query)


class HybridRetriever:
    name = "hybrid"

    def __init__(self, emb: EmbeddingRetriever, tfidf: TfidfRetriever, alpha: float = 0.5) -> None:
        self.emb, self.tfidf, self.alpha = emb, tfidf, alpha

    def search(self, query: str) -> Ranking:
        e = dict(self.emb.search(query))
        t = dict(self.tfidf.search(query))
        ids = sorted(set(e) | set(t))
        return _rank(
            ids, [self.alpha * e.get(i, 0.0) + (1 - self.alpha) * t.get(i, 0.0) for i in ids]
        )


def above_cutoff(ranking: Ranking, cutoff: float, k: int = 3) -> Ranking:
    """The chunks DETECTIVE receives: the top k at or above the cut-off (may be empty)."""
    return [(cid, s) for cid, s in ranking[:k] if s >= cutoff]
