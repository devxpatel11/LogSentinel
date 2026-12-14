"""Retrieval metrics and corpus checks (L0, L2; TESTER spec in docs/RAG.md).

Toy example (expected values computed by hand before the code ran):

| query | relevant | ranking (id: score)                       | recall@5 | RR   | cut-off 0.5      |
|-------|----------|-------------------------------------------|----------|------|------------------|
| qA    | {a, b}   | c .9, a .8, d .7, b .6, e .5, f .4        | 2/2 = 1  | 1/2  | a in top 3 >= .5 |
| qB    | {x}      | y .4, z .3, w .3, v .2, u .1, x .05       | 0/1 = 0  | 1/6  | fails            |
| qC    | {}       | k .3, m .2                                | -        | -    | .3 < .5: correct |

mean recall@5 = 0.5; MRR = (1/2 + 1/6) / 2 = 0.3333; cut-off accuracy = 2/3.
"""

from __future__ import annotations

import re

import pytest

from app.rag import metrics
from app.rag.corpus import load_corpus, parse_chunk

QA = [("c", 0.9), ("a", 0.8), ("d", 0.7), ("b", 0.6), ("e", 0.5), ("f", 0.4)]
QB = [("y", 0.4), ("z", 0.3), ("w", 0.3), ("v", 0.2), ("u", 0.1), ("x", 0.05)]
QC = [("k", 0.3), ("m", 0.2)]
RANKINGS = {"qA": QA, "qB": QB, "qC": QC}
RELEVANT = {"qA": {"a", "b"}, "qB": {"x"}, "qC": set()}


def ids(r):
    return [i for i, _ in r]


def test_recall_at_5_toy():
    assert metrics.recall_at_k(ids(QA), {"a", "b"}, 5) == 1.0
    assert metrics.recall_at_k(ids(QB), {"x"}, 5) == 0.0
    assert metrics.recall_at_k(ids(QA), {"a", "b"}, 1) == 0.0


def test_reciprocal_rank_toy():
    assert metrics.reciprocal_rank(ids(QA), {"a", "b"}) == 0.5
    assert metrics.reciprocal_rank(ids(QB), {"x"}) == pytest.approx(1 / 6)
    assert metrics.reciprocal_rank(["p", "q"], {"x"}) == 0.0


def test_recall_undefined_without_relevant():
    with pytest.raises(ValueError):
        metrics.recall_at_k(["a"], set())


def test_no_answer_scoring():
    assert metrics.no_answer_correct(QC, 0.5) is True
    assert metrics.no_answer_correct(QC, 0.25) is False
    assert metrics.no_answer_correct([], 0.5) is True


def test_aggregate_toy_values():
    r = metrics.evaluate(RANKINGS, RELEVANT, cutoff=0.5)
    assert r["n_answerable"] == 2 and r["n_no_answer"] == 1
    assert r["recall@5"] == 0.5
    assert r["mrr"] == pytest.approx(0.3333, abs=1e-4)
    assert r["answerable_passing_cutoff"] == 0.5
    assert r["no_answer_correct"] == 1.0
    assert r["cutoff_accuracy"] == pytest.approx(0.6667, abs=1e-4)


def test_passes_cutoff_needs_relevant_in_top_k():
    assert metrics.passes_cutoff(QA, {"b"}, 0.5, k=3) is False  # b is 4th
    assert metrics.passes_cutoff(QA, {"b"}, 0.5, k=4) is True


# ---- corpus checks (L0 TESTING: >= 30 chunks, >= 8 distractors, sources, safety) ----
CORPUS = load_corpus()
DESTRUCTIVE = re.compile(r"\b(delete|remove|flush|terminat\w*|drop|kill)\b", re.I)
CAUTION = re.compile(r"\b(never|do not|not\b|only|after (checking|confirming)|confirm|unsafe|"
                     r"safe to|know)\b", re.I)  # fmt: skip


def test_corpus_size_and_distractors():
    assert len(CORPUS) >= 30
    assert sum(c.kind == "distractor" for c in CORPUS) >= 8


def test_chunks_have_sources_and_length():
    for c in CORPUS:
        assert c.source_url.startswith("https://"), c.id
        assert 80 <= c.words <= 200, (c.id, c.words)
        for section in ("Symptoms:", "Probable causes", "Checks:", "Safe remediation:"):
            assert section in c.body, (c.id, section)


def test_no_destructive_remediation_without_warning():
    for c in CORPUS:
        fix = c.body.split("Safe remediation:", 1)[1]
        if DESTRUCTIVE.search(fix):
            assert CAUTION.search(fix), c.id


def test_parse_chunk_rejects_missing_fields():
    with pytest.raises(ValueError):
        parse_chunk("---\nid: x\n---\nbody")
    with pytest.raises(ValueError):
        parse_chunk("no front matter")
