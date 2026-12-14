"""pgvector storage and search for runbook chunks (L1).

Search is a pure function of (query embedding, k): ``ORDER BY embedding <=> :q LIMIT k`` with the
cosine-distance operator, returning ``[(chunk_id, distance)]``. ``use_index`` chooses between the
exact plan (index scans disabled for the transaction) and the HNSW index (sequential scans
disabled, so the planner must use it even on a tiny table). Both settings are ``SET LOCAL``, so
they end with the transaction.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import RunbookChunk
from app.rag.corpus import Chunk


def upsert_chunks(
    db: Session, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]], model: str
) -> int:
    rows = [
        {
            "id": c.id,
            "component": c.component,
            "kind": c.kind,
            "title": c.title,
            "text": c.text,
            "source_url": c.source_url,
            "sha256": c.sha256,
            "embedding": list(v),
            "model": model,
        }
        for c, v in zip(chunks, vectors, strict=True)
    ]
    if not rows:
        return 0
    stmt = pg_insert(RunbookChunk).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RunbookChunk.id],
        set_={
            k: getattr(stmt.excluded, k)
            for k in (
                "component",
                "kind",
                "title",
                "text",
                "source_url",
                "sha256",
                "embedding",
                "model",
            )
        }
        | {"updated_at": func.now()},
    )
    db.execute(stmt)
    return len(rows)


def stored_hashes(db: Session) -> dict[str, str]:
    return dict(db.execute(select(RunbookChunk.id, RunbookChunk.sha256)).all())


def delete_missing(db: Session, keep_ids: set[str]) -> int:
    gone = [i for i in stored_hashes(db) if i not in keep_ids]
    for i in gone:
        db.execute(text("DELETE FROM runbook_chunks WHERE id = :i"), {"i": i})
    return len(gone)


def search(
    db: Session, query_vec: Sequence[float], k: int = 5, use_index: bool = False
) -> list[tuple[str, float]]:
    db.execute(
        text("SET LOCAL enable_seqscan = off" if use_index else "SET LOCAL enable_indexscan = off")
    )
    dist = RunbookChunk.embedding.cosine_distance(list(query_vec))
    rows = db.execute(
        select(RunbookChunk.id, dist.label("d"))
        .order_by(dist)
        .limit(k)  # index needs ORDER BY <=> only
    ).all()
    return [(r.id, float(r.d)) for r in rows]
