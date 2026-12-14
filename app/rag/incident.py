"""Runbook retrieval for one incident (L2/L3): build the query, rank, apply the cut-off.

Query = up to ``max_query_lines`` evidence lines as the model would see them (neutralised; lines
the injection guard withheld are skipped): SCOUT's key lines first, then error-like lines, then
the rest, each cut to 200 characters. Ranking = the method chosen on dev (configs/retrieval.yaml:
hybrid of embeddings and TF-IDF). Only chunks at or above the cut-off are returned (at most k).

Vectors come either from Postgres (``from_db``: the pgvector table the API searches) or from the
exported index file (``from_index``: identical vectors, used when Docker is stopped for timed
LLM runs; equality checked by scripts/eval_retrieval.py, 50/50 identical top-5).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from app.incidents.bundle import ERROR_LIKE
from app.rag.corpus import ROOT, Chunk, load_corpus
from app.rag.retrievers import EmbeddingRetriever, HybridRetriever, TfidfRetriever, above_cutoff
from app.schemas import EvidenceBundle, ScoutOutput

CONFIG = ROOT / "configs" / "retrieval.yaml"
INDEX = ROOT / "reports" / "rag" / "runbook_index.json"


@lru_cache
def retrieval_config() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class RetrievedChunk:
    id: str
    title: str
    text: str
    score: float


def incident_query(bundle: EvidenceBundle, scout: ScoutOutput | None, max_lines: int = 5) -> str:
    from app.llm.scout import WITHHELD, shown

    key = list(scout.key_line_ids) if scout else []
    held = set(scout.withheld_line_ids) if scout else set()
    by_id = {ln.id: ln for ln in bundle.lines}
    errors = [ln.id for ln in bundle.lines if ERROR_LIKE.search(ln.text)]
    order = list(dict.fromkeys(key + errors + [ln.id for ln in bundle.lines]))
    picked = []
    for i in order:
        if i in held or i not in by_id:
            continue
        text = shown(by_id[i].text)
        if text == WITHHELD:
            continue
        picked.append(text[:200])
        if len(picked) == max_lines:
            break
    return "\n".join(picked)


class RunbookRetriever:
    def __init__(
        self,
        chunks: Sequence[Chunk],
        vectors: dict[str, Sequence[float]],
        embed_query: Callable[[str], Sequence[float]],
        cfg: dict | None = None,
    ) -> None:
        self.cfg = cfg or retrieval_config()
        known = [c for c in chunks if c.id in vectors]
        self.chunks = {c.id: c for c in known}
        emb = EmbeddingRetriever([c.id for c in known], [vectors[c.id] for c in known], embed_query)
        tfidf = TfidfRetriever(known)
        method = self.cfg["method"]
        self.ranker = {
            "embedding": emb,
            "tfidf": tfidf,
            "hybrid": HybridRetriever(emb, tfidf, self.cfg["alpha"]),
        }[method]

    def retrieve(self, query: str) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        hits = above_cutoff(self.ranker.search(query), self.cfg["cutoff"], self.cfg["k"])
        return [
            RetrievedChunk(i, self.chunks[i].title, self.chunks[i].text, round(s, 4))
            for i, s in hits
        ]

    @classmethod
    def from_index(
        cls, embed_query: Callable[[str], Sequence[float]] | None = None, path: Path = INDEX
    ) -> RunbookRetriever:
        data = json.loads(path.read_text(encoding="utf-8"))
        vectors = dict(zip([c["id"] for c in data["chunks"]], data["vectors"], strict=True))
        return cls(load_corpus(), vectors, embed_query or _ollama_query)

    @classmethod
    def from_db(
        cls,
        sessions,
        embed_query: Callable[[str], Sequence[float]] | None = None,  # type: ignore[no-untyped-def]
    ) -> RunbookRetriever:
        from sqlalchemy import select

        from app.db.models import RunbookChunk

        with sessions() as db:
            rows = db.execute(select(RunbookChunk.id, RunbookChunk.embedding)).all()
        return cls(
            load_corpus(), {r.id: list(r.embedding) for r in rows}, embed_query or _ollama_query
        )


def _ollama_query(text: str) -> list[float]:
    from app.rag.embed import embed

    return embed([text], kind="query")[0]
