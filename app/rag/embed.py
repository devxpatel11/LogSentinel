"""Embeddings through Ollama (L1): nomic-embed-text, 768 dimensions (Ollama model page).

nomic-embed-text is trained with task prefixes: documents are embedded as
``"search_document: <text>"`` and queries as ``"search_query: <text>"`` (configs/models.yaml,
``embeddings``). Vectors are L2-normalised here, so cosine similarity = dot product and pgvector's
cosine distance = 1 - similarity.
"""

from __future__ import annotations

from collections.abc import Sequence

import httpx

from app.llm.config import ModelsConfig, get_models_config

DIM = 768


class EmbeddingError(RuntimeError):
    """Ollama could not produce embeddings (down, unknown model, wrong dimension)."""


def embed(
    texts: Sequence[str],
    kind: str = "document",
    config: ModelsConfig | None = None,
    timeout: float = 120.0,
) -> list[list[float]]:
    cfg = config or get_models_config()
    prefix = cfg.embeddings.prefix_document if kind == "document" else cfg.embeddings.prefix_query
    try:
        r = httpx.post(
            f"{cfg.api_base}/api/embed",
            json={"model": cfg.embeddings.model, "input": [prefix + t for t in texts]},
            timeout=timeout,
        )
        r.raise_for_status()
        vectors = r.json()["embeddings"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise EmbeddingError(f"embedding failed: {type(exc).__name__}: {str(exc)[:200]}") from exc
    out = []
    for v in vectors:
        if len(v) != DIM:
            raise EmbeddingError(f"expected {DIM} dimensions, got {len(v)}")
        norm = sum(x * x for x in v) ** 0.5 or 1.0
        out.append([x / norm for x in v])
    return out
