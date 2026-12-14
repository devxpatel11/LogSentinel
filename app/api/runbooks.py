"""Runbook search for debugging retrieval (L1): ``GET /v1/runbooks/search?q=...&k=5``.

Authenticated and rate-limited like every /v1 endpoint. The query is embedded with the same model
and query prefix as the evaluation, then searched with exact cosine distance in pgvector. Returns
ids, titles, sources and distances only (the chunk text is in the repository, not needed here).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from app.api.deps import DbSession, RateLimitedKey
from app.core.errors import ApiError
from app.db.models import RunbookChunk
from app.rag import store
from app.rag.embed import EmbeddingError, embed

router = APIRouter(prefix="/v1/runbooks", tags=["runbooks"])


class RunbookHit(BaseModel):
    id: str
    title: str
    component: str
    source_url: str
    distance: float  # cosine distance, 0 = same direction
    similarity: float  # 1 - distance


class RunbookSearchResult(BaseModel):
    query: str
    hits: list[RunbookHit]


@router.get(
    "/search",
    response_model=RunbookSearchResult,
    summary="Search the runbook corpus by meaning (embedding similarity)",
    responses={
        401: {"description": "Missing, unknown or revoked API key"},
        422: {"description": "q empty or longer than 500 characters, or k outside 1..20"},
        429: {"description": "Rate limit exceeded; see Retry-After"},
        503: {"description": "Embedding model unavailable (Ollama not reachable)"},
    },
)
def search_runbooks(
    request: Request,
    db: DbSession,
    _key: RateLimitedKey,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    k: Annotated[int, Query(ge=1, le=20)] = 5,
) -> RunbookSearchResult:
    embedder = getattr(request.app.state, "query_embedder", None) or (
        lambda text: embed([text], kind="query")[0]
    )
    try:
        vec = embedder(q)
    except EmbeddingError:
        raise ApiError(503, "embeddings_unavailable", "Embedding model unavailable.") from None
    found = store.search(db, vec, k)
    rows = {
        r.id: r for r in db.query(RunbookChunk).filter(RunbookChunk.id.in_([i for i, _ in found]))
    }
    hits = [
        RunbookHit(
            id=i,
            title=rows[i].title,
            component=rows[i].component,
            source_url=rows[i].source_url,
            distance=round(d, 6),
            similarity=round(1 - d, 6),
        )
        for i, d in found
    ]
    return RunbookSearchResult(query=q, hits=hits)
