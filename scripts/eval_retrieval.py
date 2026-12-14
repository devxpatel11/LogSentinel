"""Evaluate runbook retrieval (L2): TF-IDF vs embeddings vs hybrid, recall@5 and MRR.

    python scripts/eval_retrieval.py --split dev       # choose method + cut-offs, exact vs HNSW
    python scripts/eval_retrieval.py --split heldout   # ONE final run with the dev choices

Queries: benchmark/retrieval/queries.csv (50 = 40 with known relevant chunks + 10 with none;
dev 25 / held-out 25, fixed before any evaluation). Protocol (TESTER spec, docs/RAG.md):

* every method ranks all chunks; recall@5 and MRR over the answerable queries;
* the cut-off per method is chosen on DEV ONLY: the value that maximises cut-off accuracy
  (answerable queries with a relevant chunk in the top 3 at/above the cut-off + no-answer queries
  whose best score is below it), ties -> the midpoint of the best range; candidates are midpoints
  between consecutive observed top scores;
* the method DETECTIVE uses is chosen on dev (recall@5, then MRR, then cut-off accuracy);
* held-out is evaluated once with the dev method and cut-offs; a second run is refused
  (reports/rag/heldout_final.json exists).

The embedding method reads vectors from Postgres (pgvector, exact search) on dev and checks that
the exported index (reports/rag/runbook_index.json) ranks identically, then uses the index.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.rag import metrics  # noqa: E402
from app.rag.corpus import load_corpus  # noqa: E402
from app.rag.embed import embed  # noqa: E402
from app.rag.retrievers import EmbeddingRetriever, HybridRetriever, TfidfRetriever  # noqa: E402

QUERIES = ROOT / "benchmark" / "retrieval" / "queries.csv"
OUT = ROOT / "reports" / "rag"
INDEX = OUT / "runbook_index.json"
CHOICE = OUT / "dev_choice.json"
FINAL = OUT / "heldout_final.json"


def load_queries(split: str) -> list[dict]:
    with QUERIES.open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["split"] == split]
    for r in rows:
        r["rel"] = {x for x in r["relevant"].split(";") if x}
    return rows


def choose_cutoff(rankings: dict, relevant: dict) -> float:
    tops = sorted({r[0][1] for r in rankings.values()})
    cands = [tops[0] - 1e-3] + [(a + b) / 2 for a, b in zip(tops, tops[1:], strict=False)]
    cands.append(tops[-1] + 1e-3)
    scored = [(metrics.evaluate(rankings, relevant, c)["cutoff_accuracy"], c) for c in cands]
    best = max(s for s, _ in scored)
    good = [c for s, c in scored if s == best]
    return round((min(good) + max(good)) / 2, 4)


def retrievers(qvecs: dict[str, list[float]]) -> dict:
    chunks = load_corpus()
    emb = EmbeddingRetriever.from_index(INDEX, lambda q: qvecs[q])
    index_ids = [c["id"] for c in json.loads(INDEX.read_text(encoding="utf-8"))["chunks"]]
    if sorted(index_ids) != sorted(c.id for c in chunks):
        raise SystemExit("runbook_index.json is out of date: run scripts/ingest_runbooks.py")
    tfidf = TfidfRetriever(chunks)
    return {"tfidf": tfidf, "embedding": emb, "hybrid": HybridRetriever(emb, tfidf, 0.5)}


def pg_checks(queries: list[dict], qvecs: dict, emb: EmbeddingRetriever) -> dict:
    """Exact pgvector vs exported index (must be identical) and exact vs HNSW top-5 overlap."""
    from app.db.session import get_sessionmaker
    from app.rag import store

    sessions = get_sessionmaker()
    same, overlap, t_exact, t_hnsw = 0, [], [], []
    for q in queries:
        v = qvecs[q["query"]]
        with sessions() as db:
            t0 = time.perf_counter()
            exact = store.search(db, v, 5, use_index=False)
            t1 = time.perf_counter()
            db.rollback()
        with sessions() as db:
            t2 = time.perf_counter()
            hnsw = store.search(db, v, 5, use_index=True)
            t3 = time.perf_counter()
            db.rollback()
        t_exact.append((t1 - t0) * 1000)
        t_hnsw.append((t3 - t2) * 1000)
        mine = [i for i, _ in emb.search(q["query"])[:5]]
        same += mine == [i for i, _ in exact]
        overlap.append(len({i for i, _ in exact} & {i for i, _ in hnsw}) / 5)
    return {
        "queries": len(queries),
        "index_equals_pgvector_exact_top5": f"{same}/{len(queries)}",
        "exact_vs_hnsw_top5_overlap_mean": round(statistics.mean(overlap), 4),
        "exact_ms_median": round(statistics.median(t_exact), 2),
        "hnsw_ms_median": round(statistics.median(t_hnsw), 2),
    }


def table(results: dict, k: int = 5) -> str:
    rows = [
        "| Method | recall@5 | MRR | cut-off | answerable passing cut-off | "
        "no-answer correct | cut-off accuracy |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, r in results.items():
        rows.append(
            f"| {name} | {r[f'recall@{k}']:.3f} | {r['mrr']:.3f} | {r['cutoff']} | "
            f"{r['answerable_passing_cutoff']:.3f} | {r['no_answer_correct']:.3f} | "
            f"{r['cutoff_accuracy']:.3f} |"
        )
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=["dev", "heldout"], required=True)
    args = ap.parse_args(argv)
    if args.split == "heldout":
        if FINAL.exists():
            print(
                f"refused: the held-out evaluation already ran ({FINAL.relative_to(ROOT)}); "
                "it is evaluated once."
            )
            return 2
        if not CHOICE.exists():
            print("refused: run --split dev first (method and cut-offs come from dev)")
            return 2
    queries = load_queries(args.split)
    texts = [q["query"] for q in queries]
    # dev also embeds the held-out queries, ONLY for the exact-vs-HNSW and index checks (no scores)
    every = texts + ([q["query"] for q in load_queries("heldout")] if args.split == "dev" else [])
    qvecs = dict(zip(every, embed(every, kind="query"), strict=True))
    rets = retrievers(qvecs)
    relevant = {q["query"]: q["rel"] for q in queries}
    rankings = {name: {t: r.search(t) for t in texts} for name, r in rets.items()}
    out: dict = {"split": args.split, "n_queries": len(queries), "results": {}}
    if args.split == "dev":
        cutoffs = {name: choose_cutoff(rankings[name], relevant) for name in rets}
    else:
        choice = json.loads(CHOICE.read_text(encoding="utf-8"))
        cutoffs = choice["cutoffs"]
    for name in rets:
        out["results"][name] = metrics.evaluate(rankings[name], relevant, cutoffs[name])
    if args.split == "dev":
        best = max(
            rets,
            key=lambda n: (
                out["results"][n]["recall@5"],
                out["results"][n]["mrr"],
                out["results"][n]["cutoff_accuracy"],
            ),
        )
        out["chosen_method"] = best
        out["pgvector_checks"] = pg_checks(
            load_queries("dev") + load_queries("heldout"), qvecs, rets["embedding"]
        )
        CHOICE.write_text(
            json.dumps({"method": best, "cutoffs": cutoffs, "k": 3}, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        out["chosen_method"] = json.loads(CHOICE.read_text(encoding="utf-8"))["method"]
    out["per_query"] = {
        q["qid"]: {
            name: [[i, round(s, 4)] for i, s in rankings[name][q["query"]][:3]] for name in rets
        }
        | {"relevant": sorted(q["rel"])}
        for q in queries
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = FINAL if args.split == "heldout" else OUT / "dev.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    md = table(out["results"])
    (OUT / f"{path.stem}.md").write_text(f"# Retrieval — {args.split}\n\n{md}\n", encoding="utf-8")
    print(md)
    print(f"chosen method: {out['chosen_method']} (cut-offs {cutoffs})")
    if "pgvector_checks" in out:
        print("pgvector:", json.dumps(out["pgvector_checks"]))
    print(f"saved {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
