"""Schema tests (K0). Masterbook minimum: invalid category, citation of a non-existent line,
confidence 1.2 and an extra field are all rejected.

| #   | Case                                             | Expected        |
|-----|--------------------------------------------------|-----------------|
| C01 | valid ScoutReply with bundle context             | accepted        |
| C02 | category outside the enum                        | rejected        |
| C03 | key_line_ids cites line 9 of a 3-line bundle     | rejected        |
| C04 | Hypothesis confidence 1.2 / -0.1                 | rejected        |
| C05 | extra field in any schema                        | rejected        |
| C06 | more than 5 key lines; duplicate line ids        | rejected        |
| C07 | bundle line ids not 1..n / window reversed       | rejected        |
| C08 | Detective: duplicate hypothesis ids; 4 hypotheses| rejected        |
| C09 | Judge: verdict for unknown hypothesis            | rejected        |
| C10 | Judge: best hypothesis not "supported"           | rejected        |
| C11 | runbook chunk not retrieved                      | rejected        |
| C12 | JSON schema given to the LLM has no system fields| no "fallback"   |
| C13 | Report: valid; empty action                      | accepted / rejected |
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas import (
    Category,
    DetectiveOutput,
    EvidenceBundle,
    Hypothesis,
    JudgeOutput,
    ReportOutput,
    ScoutOutput,
    ScoutReply,
)

CTX = {"line_ids": {1, 2, 3}}
T0, T1 = datetime(2026, 12, 1, 10, tzinfo=UTC), datetime(2026, 12, 1, 10, 5, tzinfo=UTC)


def bundle(**over):  # type: ignore[no-untyped-def]
    data = {
        "incident_id": "inc-0123456789ab", "window_start": T0, "window_end": T1,
        "n_sessions": 2, "session_ids": ["blk_1", "blk_2"],
        "top_templates": [{"template": "writeBlock <*> received exception <*>", "count": 3,
                           "score": 4.2}],
        "lines": [{"id": i, "text": f"line {i}"} for i in (1, 2, 3)], "token_count": 120,
    } | over  # fmt: skip
    return EvidenceBundle.model_validate(data)


def hyp(**over):  # type: ignore[no-untyped-def]
    return {"id": "H1", "category": "network", "cause": "socket timeouts between datanodes",
            "evidence_line_ids": [1, 2], "confidence": 0.7} | over  # fmt: skip


def test_c01_valid_scout() -> None:
    r = ScoutReply.model_validate_json(
        '{"category": "network", "needs_analysis": true, "key_line_ids": [1, 3]}', context=CTX
    )
    assert r.category is Category.network and bundle().line_ids() == {1, 2, 3}


def test_c02_invalid_category() -> None:
    with pytest.raises(ValidationError, match="category"):
        ScoutReply.model_validate({"category": "disk", "needs_analysis": False}, context=CTX)


def test_c03_citation_not_in_bundle() -> None:
    with pytest.raises(ValidationError, match=r"\[9\] are not in the evidence bundle"):
        ScoutReply.model_validate(
            {"category": "storage", "needs_analysis": True, "key_line_ids": [1, 9]}, context=CTX
        )
    with pytest.raises(ValidationError, match="not in the evidence bundle"):
        DetectiveOutput.model_validate({"hypotheses": [hyp(evidence_line_ids=[4])]}, context=CTX)


@pytest.mark.parametrize("c", [1.2, -0.1])
def test_c04_confidence_range(c: float) -> None:
    with pytest.raises(ValidationError, match="confidence"):
        Hypothesis.model_validate(hyp(confidence=c), context=CTX)


@pytest.mark.parametrize(
    "model,data",
    [
        (ScoutReply, {"category": "network", "needs_analysis": True, "explanation": "x"}),
        (Hypothesis, hyp(note="extra")),
        (ReportOutput, {"title": "Disk full", "category": "storage", "summary": "x" * 30,
                        "root_cause": "disk full", "confidence": 0.5, "markdown": "#"}),
    ],
)  # fmt: skip
def test_c05_extra_field(model, data) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        model.model_validate(data, context=CTX)


def test_c06_list_limits_and_duplicates() -> None:
    ctx = {"line_ids": set(range(1, 11))}
    with pytest.raises(ValidationError, match="at most 5"):
        ScoutReply.model_validate({"category": "network", "needs_analysis": True,
                                   "key_line_ids": [1, 2, 3, 4, 5, 6]}, context=ctx)  # fmt: skip
    with pytest.raises(ValidationError, match="duplicate"):
        ScoutReply.model_validate({"category": "network", "needs_analysis": True,
                                   "key_line_ids": [2, 2]}, context=ctx)  # fmt: skip


def test_c07_bundle_consistency() -> None:
    with pytest.raises(ValidationError, match="contiguous"):
        bundle(lines=[{"id": 1, "text": "a"}, {"id": 3, "text": "b"}])
    with pytest.raises(ValidationError, match="before window_start"):
        bundle(window_start=T1, window_end=T0)
    with pytest.raises(ValidationError):
        bundle(lines=[{"id": i, "text": "x"} for i in range(1, 42)])  # > 40 lines


def test_c08_detective_limits() -> None:
    with pytest.raises(ValidationError, match="unique"):
        DetectiveOutput.model_validate({"hypotheses": [hyp(), hyp()]}, context=CTX)
    four = [hyp(id=f"H{i}") for i in (1, 2, 3)] + [hyp(id="H3")]
    with pytest.raises(ValidationError):
        DetectiveOutput.model_validate({"hypotheses": four}, context=CTX)


def test_c09_judge_unknown_hypothesis() -> None:
    data = {"verdicts": [{"hypothesis_id": "H2", "verdict": "supported", "reason": "lines 1-2"}]}
    with pytest.raises(ValidationError, match="unknown hypotheses"):
        JudgeOutput.model_validate(data, context={"hypothesis_ids": {"H1"}})


def test_c10_judge_best_must_be_supported() -> None:
    data = {"verdicts": [{"hypothesis_id": "H1", "verdict": "contradicted", "reason": "no"
                          " evidence"}], "best_hypothesis_id": "H1"}  # fmt: skip
    with pytest.raises(ValidationError, match="supported"):
        JudgeOutput.model_validate(data, context={"hypothesis_ids": {"H1"}})
    data["verdicts"][0]["verdict"] = "supported"
    assert JudgeOutput.model_validate(data, context={"hypothesis_ids": {"H1"}}).best_hypothesis_id


def test_c11_runbook_chunk_must_be_retrieved() -> None:
    with pytest.raises(ValidationError, match="not retrieved"):
        Hypothesis.model_validate(hyp(runbook_chunk_ids=["rb-9"]),
                                  context=CTX | {"chunk_ids": {"rb-1"}})  # fmt: skip


def test_c12_llm_schema_has_no_system_fields() -> None:
    props = ScoutReply.model_json_schema()["properties"]
    assert set(props) == {"category", "needs_analysis", "key_line_ids"}
    assert "fallback" in ScoutOutput.model_json_schema()["properties"]
    assert ScoutReply.model_json_schema()["additionalProperties"] is False


def test_c13_report() -> None:
    ok = {"title": "Datanode write failures", "category": "network",
          "summary": "Several writes timed out between datanodes in five minutes.",
          "root_cause": "network timeouts", "evidence_line_ids": [1], "actions": ["check NIC"],
          "confidence": 0.6}  # fmt: skip
    assert ReportOutput.model_validate(ok, context=CTX).category is Category.network
    with pytest.raises(ValidationError, match="3..200"):
        ReportOutput.model_validate(ok | {"actions": [""]}, context=CTX)
