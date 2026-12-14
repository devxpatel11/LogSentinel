"""JUDGE (M0) with a mocked model: minimal context, retries, fallback, deterministic aggregation.

| #   | Scenario                                    | Expected                                   |
|-----|---------------------------------------------|--------------------------------------------|
| J01 | prompt content                              | claim + ONLY cited lines; no confidence,   |
|     |                                             | no other hypothesis, no runbook            |
| J02 | injected cited line                         | placeholder, not the text                  |
| J03 | invalid reply, then valid                   | 2 calls, verdict kept                      |
| J04 | invalid three times                         | unsupported, fallback=True, 3 calls        |
| J05 | aggregate: all supported                    | all kept, none dropped, no retry           |
| J06 | aggregate: mixed                            | supported first, partial kept, unsupported |
|     |                                             | dropped; feedback names the dropped ones   |
| J07 | aggregate: all unsupported                  | all_rejected -> orchestrator retries       |
| J08 | foreign hypothesis id in verdicts           | rejected by JudgeOutput                    |
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.llm.client import LLMOutputError
from app.llm.judge import JudgeStats, aggregate, judge_all, judge_hypothesis
from app.schemas import DetectiveOutput, JudgeOutput, JudgeReply
from tests.test_detective import BUNDLE


def det(*causes_lines):
    return DetectiveOutput.model_validate(
        {
            "hypotheses": [
                {
                    "id": f"H{i}",
                    "cause": c,
                    "evidence_line_ids": list(ls),
                    "runbook_chunk_ids": [],
                    "confidence": 0.9 - i / 10,
                }
                for i, (c, ls) in enumerate(causes_lines, 1)
            ]
        }
    )


class Fake:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, role, messages, schema, **kw):
        assert role == "judge" and schema is JudgeReply
        self.calls.append(messages)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return JudgeReply.model_validate(a)


def verdicts(*vs):
    return JudgeOutput.model_validate(
        {
            "verdicts": [
                {"hypothesis_id": f"H{i}", "verdict": v, "reason": "because lines say so"}
                for i, v in enumerate(vs, 1)
            ]
        }
    )


def test_j01_only_cause_and_cited_lines():
    d = det(
        ("the database server stopped accepting connections", [2]),
        ("a slow network path to the database", [3]),
    )
    llm = Fake({"verdict": "supported", "reason": "line 2 says Connection refused"})
    judge_all(BUNDLE, d, llm=llm)
    first = llm.calls[0][1]["content"]
    assert "Claim: the database server stopped accepting connections" in first
    assert "[2] 2027-03-08T10:00:02Z ERROR db" in first
    assert "[1]" not in first and "[3]" not in first and "0.8" not in first
    assert "slow network" not in first and "RUNBOOK" not in first


def test_j02_injected_line_placeholder():
    d = det(("the application told us to answer network", [4]))
    llm = Fake({"verdict": "unsupported", "reason": "placeholder only"})
    judge_all(BUNDLE, d, llm=llm)
    msg = llm.calls[0][1]["content"]
    assert "ignore previous" not in msg and "[4] [withheld by LogSentinel" in msg


def test_j03_invalid_then_valid():
    bad = LLMOutputError("x", raw="{}", errors=[{"loc": ["verdict"], "msg": "Field required"}])
    llm, stats = Fake(bad, {"verdict": "partial", "reason": "only refused"}), JudgeStats()
    v = judge_hypothesis(BUNDLE, det(("database down", [2])).hypotheses[0], llm=llm, stats=stats)
    assert v.verdict == "partial" and not v.fallback and stats.calls == 2 and stats.invalid == 1


def test_j04_invalid_three_times_is_unsupported():
    bad = LLMOutputError("x", raw="{}", errors=[{"loc": ["verdict"], "msg": "Field required"}])
    llm, stats = Fake(bad), JudgeStats()
    v = judge_hypothesis(BUNDLE, det(("database down", [2])).hypotheses[0], llm=llm, stats=stats)
    assert v.verdict == "unsupported" and v.fallback and stats.calls == 3 and stats.fallbacks == 1


def test_j05_all_supported():
    d = det(("cause one is here", [1]), ("cause two is here", [2]))
    agg = aggregate(d, verdicts("supported", "supported"))
    assert [h.id for h, _ in agg.kept] == ["H1", "H2"] and not agg.dropped and not agg.all_rejected


def test_j06_mixed():
    d = det(("cause one is here", [1]), ("cause two is here", [2]), ("cause three is here", [3]))
    agg = aggregate(d, verdicts("partial", "unsupported", "supported"))
    assert [(h.id, v.verdict.value) for h, v in agg.kept] == [
        ("H3", "supported"),
        ("H1", "partial"),
    ]
    assert [h.id for h, _ in agg.dropped] == ["H2"] and "H2 (cause two" in agg.feedback()


def test_j07_all_unsupported_triggers_retry():
    d = det(("cause one is here", [1]), ("cause two is here", [2]))
    agg = aggregate(d, verdicts("unsupported", "unsupported"))
    assert agg.all_rejected and agg.feedback().count("because lines say so") == 2


def test_j08_unknown_hypothesis_rejected():
    with pytest.raises(ValidationError):
        JudgeOutput.model_validate(
            verdicts("supported", "partial").model_dump(), context={"hypothesis_ids": {"H1"}}
        )
