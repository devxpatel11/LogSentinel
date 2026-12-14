"""Deterministic citation checker (L3). Masterbook cases: valid, missing line, unknown chunk,
empty evidence, duplicate hypotheses; plus a near-duplicate and several problems at once."""

from __future__ import annotations

from app.llm.citations import check_citations
from app.schemas import DetectiveReply, HypothesisReply

LINES = {1, 2, 3, 4}
CHUNKS = ["pg-conn-refused-01", "pool-exhausted-01"]


def reply(*hyps: dict) -> DetectiveReply:
    return DetectiveReply.model_validate({"hypotheses": list(hyps)})


def h(cause="the database server stopped accepting connections", lines=(1, 2), chunks=(), conf=0.7):
    return {
        "cause": cause,
        "evidence_line_ids": list(lines),
        "runbook_chunk_ids": list(chunks),
        "confidence": conf,
    }


def test_valid_reply_has_no_problems():
    r = reply(h(chunks=["pg-conn-refused-01"]), h("the connection pool ran out", (3,), conf=0.2))
    assert check_citations(r, LINES, CHUNKS) == []


def test_missing_line():
    problems = check_citations(reply(h(lines=(2, 9))), LINES, CHUNKS)
    assert len(problems) == 1 and "[9]" in problems[0] and "not in the bundle" in problems[0]


def test_unknown_chunk():
    problems = check_citations(reply(h(chunks=["redis-oom-01"])), LINES, CHUNKS)
    assert len(problems) == 1 and "redis-oom-01" in problems[0] and "not provided" in problems[0]


def test_unknown_chunk_when_none_provided():
    problems = check_citations(reply(h(chunks=["pg-conn-refused-01"])), LINES, [])
    assert problems and "provided: none" in problems[0]


def test_empty_evidence():
    # the JSON schema already requires >= 1 line; the checker must not rely on that
    bad = DetectiveReply.model_construct(
        hypotheses=[
            HypothesisReply.model_construct(
                cause="something failed somewhere",
                evidence_line_ids=[],
                runbook_chunk_ids=[],
                confidence=0.5,
            )
        ]
    )
    assert check_citations(bad, LINES, CHUNKS) == ["hypothesis 1 cites no log line"]


def test_duplicate_hypotheses():
    problems = check_citations(
        reply(h(), h("The database server stopped accepting connections!")), LINES, CHUNKS
    )
    assert problems == ["hypothesis 2 duplicates hypothesis 1"]


def test_near_duplicate_same_lines():
    problems = check_citations(
        reply(h(), h("the database server stopped accepting new connections")), LINES, CHUNKS
    )
    assert problems == ["hypothesis 2 duplicates hypothesis 1"]


def test_different_cause_same_lines_is_allowed():
    assert (
        check_citations(reply(h(), h("a firewall started rejecting port 5432")), LINES, CHUNKS)
        == []
    )


def test_several_problems_reported_together():
    problems = check_citations(reply(h(lines=(7,), chunks=["x-01"])), LINES, CHUNKS)
    assert len(problems) == 2


def test_withheld_line_is_not_evidence():
    """M3 E5: a line replaced by the injection placeholder can never be cited."""
    problems = check_citations(reply(h(lines=(2, 4))), LINES, CHUNKS, withheld=[4])
    assert len(problems) == 1 and "withheld line(s) [4]" in problems[0]
    assert check_citations(reply(h(lines=(2,))), LINES, CHUNKS, withheld=[4]) == []
