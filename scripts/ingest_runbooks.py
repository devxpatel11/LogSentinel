"""Embed runbooks/*.md with nomic-embed-text (Ollama) and upsert them into runbook_chunks (L1).

    python scripts/ingest_runbooks.py [--force]

Only chunks whose text changed (sha256) are re-embedded; chunks whose file was removed are deleted.
Afterwards the stored vectors are exported to reports/rag/runbook_index.json, the same vectors in
the same order, so evaluation and benchmark runs can rank without the database (Docker stopped
during timed LLM runs). Prints a summary and three manual sanity queries.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.db.models import RunbookChunk  # noqa: E402
from app.db.session import get_sessionmaker  # noqa: E402
from app.llm.config import get_models_config  # noqa: E402
from app.rag import store  # noqa: E402
from app.rag.corpus import load_corpus  # noqa: E402
from app.rag.embed import embed  # noqa: E402

INDEX = ROOT / "reports" / "rag" / "runbook_index.json"
SANITY = [
    ("QueuePool limit of size 5 overflow 5 reached, connection timed out", "pool-exhausted-01"),
    ("could not extend file: No space left on device", "pg-disk-full-01"),
    ("Child process died, then Started server process", "app-worker-died-01"),
]


def export_index(db) -> int:  # type: ignore[no-untyped-def]
    rows = db.execute(select(RunbookChunk).order_by(RunbookChunk.id)).scalars().all()
    data = {
        "model": rows[0].model if rows else None,
        "dim": 768,
        "chunks": [
            {"id": r.id, "sha256": r.sha256, "kind": r.kind, "title": r.title} for r in rows
        ],
        "vectors": [[round(float(x), 7) for x in r.embedding] for r in rows],
    }
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="re-embed every chunk")
    ap.add_argument(
        "--no-export",
        action="store_true",
        help="skip reports/rag/runbook_index.json (production containers: an evaluation artefact)",
    )
    args = ap.parse_args(argv)
    chunks = load_corpus()
    model = get_models_config().embeddings.model
    sessions = get_sessionmaker()
    with sessions() as db:
        old = store.stored_hashes(db)
        todo = [c for c in chunks if args.force or old.get(c.id) != c.sha256]
        t0 = time.perf_counter()
        vectors = embed([c.text for c in todo]) if todo else []
        secs = time.perf_counter() - t0
        n = store.upsert_chunks(db, todo, vectors, model)
        removed = store.delete_missing(db, {c.id for c in chunks})
        db.commit()
        exported = "skipped" if args.no_export else export_index(db)
        print(
            f"corpus {len(chunks)} chunks ({sum(c.kind == 'distractor' for c in chunks)} "
            f"distractors); embedded {n} in {secs:.1f} s; removed {removed}; "
            f"index exported: {exported} vectors -> reports/rag/runbook_index.json"
        )
    with sessions() as db:
        ok = 0
        for q, want in SANITY:
            hits = store.search(db, embed([q], kind="query")[0], k=3)
            hit = want in [i for i, _ in hits]
            ok += hit
            print(
                f"  sanity {'OK  ' if hit else 'MISS'} {q[:60]!r} -> "
                + ", ".join(f"{i} ({1 - d:.3f})" for i, d in hits)
            )
        db.rollback()
    print(f"sanity queries: {ok}/{len(SANITY)} expected chunk in top 3")
    return 0 if ok == len(SANITY) else 1


if __name__ == "__main__":
    raise SystemExit(main())
