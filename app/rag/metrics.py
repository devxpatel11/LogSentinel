"""Retrieval metrics (L2), written by hand; toy example in tests/test_retrieval_metrics.py.

* recall@k for one query = |relevant ids in the top k| / |relevant ids|; averaged over the
  queries that HAVE a relevant chunk.
* reciprocal rank = 1 / rank of the first relevant id in the full ranking (0 if none appears);
  MRR = its mean over the answerable queries.
* A no-answer query (no relevant chunk) is answered correctly when every result scores below the
  cut-off, i.e. the best score is below it: then DETECTIVE is told "no relevant runbook found".
* An answerable query passes the cut-off when at least one relevant id in the top k scores at or
  above the cut-off (the chunk would actually reach DETECTIVE).
"""

from __future__ import annotations

from collections.abc import Sequence

Ranking = Sequence[tuple[str, float]]  # (chunk id, similarity), best first


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int = 5) -> float:
    if not relevant:
        raise ValueError("recall is undefined for a query without relevant ids")
    return len(set(ranked[:k]) & relevant) / len(relevant)


def reciprocal_rank(ranked: Sequence[str], relevant: set[str]) -> float:
    for i, cid in enumerate(ranked, start=1):
        if cid in relevant:
            return 1.0 / i
    return 0.0


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def no_answer_correct(ranking: Ranking, cutoff: float) -> bool:
    return not ranking or ranking[0][1] < cutoff


def passes_cutoff(ranking: Ranking, relevant: set[str], cutoff: float, k: int = 3) -> bool:
    return any(cid in relevant and score >= cutoff for cid, score in ranking[:k])


def evaluate(
    rankings: dict[str, Ranking],
    relevant: dict[str, set[str]],
    cutoff: float,
    k: int = 5,
    k_cut: int = 3,
) -> dict:
    """Aggregate metrics over a query set. ``relevant[q]`` empty = a no-answer query."""
    ans = [q for q in rankings if relevant[q]]
    none = [q for q in rankings if not relevant[q]]
    ids = {q: [cid for cid, _ in rankings[q]] for q in rankings}
    rec = [recall_at_k(ids[q], relevant[q], k) for q in ans]
    rr = [reciprocal_rank(ids[q], relevant[q]) for q in ans]
    ok_ans = [passes_cutoff(rankings[q], relevant[q], cutoff, k_cut) for q in ans]
    ok_none = [no_answer_correct(rankings[q], cutoff) for q in none]
    return {
        "n_answerable": len(ans),
        "n_no_answer": len(none),
        f"recall@{k}": round(mean(rec), 4),
        "mrr": round(mean(rr), 4),
        "cutoff": cutoff,
        "answerable_passing_cutoff": round(mean([float(x) for x in ok_ans]), 4),
        "no_answer_correct": round(mean([float(x) for x in ok_none]), 4) if none else None,
        "cutoff_accuracy": round(mean([float(x) for x in ok_ans + ok_none]), 4),
    }
