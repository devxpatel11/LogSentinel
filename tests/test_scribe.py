"""SCRIBE (M1): deterministic fact checker (masterbook's five cases + extras), report checks,
retry, deterministic fallback, code-set severity and title.

Fact-checker cases (BUILDER prompt): clean report; invented number; invented timestamp; invented
hostname in backticks; a number appearing only inside a larger number (substring trap).
"""

from __future__ import annotations

from app.llm.factcheck import check_report
from app.llm.judge import Aggregate
from app.llm.scribe import (
    NO_CAUSE,
    deterministic_report,
    report_problems,
    run_scribe,
    scribe_input,
    severity,
    ticket_title,
)
from app.rag.incident import RetrievedChunk
from app.schemas import Category, Hypothesis, HypothesisVerdict
from tests.test_detective import BUNDLE

SOURCE = (
    "Incident inc-0123456789ab; window 2027-03-08T10:00:00+00:00; sessions 500\n"
    '[2] ERROR db: connection to server at "db", port 5432 failed: Connection refused\n'
    "pool size 5 overflow 10, timeout 3.00"
)


def test_f1_clean_report():
    md = (
        '## Summary\nPort 5432 refused connections from "db" since 2027-03-08T10:00:00+00:00.\n'
        "## Evidence\n1. Line 2 shows `Connection refused`; pool size 5, timeout 3.00."
    )
    assert check_report(md, SOURCE) == []


def test_f2_invented_number():
    assert check_report("About 42 requests failed.", SOURCE) == ["number not in input: 42"]


def test_f3_invented_timestamp():
    v = check_report("It started at 2027-03-08T09:59:00Z.", SOURCE)
    assert v == ["timestamp not in input: 2027-03-08T09:59:00Z"]


def test_f4_invented_hostname_in_backticks():
    v = check_report("The host `db-primary-2` refused connections.", SOURCE)
    assert v == ["quoted text not in input: 'db-primary-2'"]


def test_f5_substring_trap():
    assert check_report("Only 50 sessions were affected.", SOURCE) == ["number not in input: 50"]
    assert check_report("Pool timeout 3.0 s.", SOURCE) == ["number not in input: 3.0"]
    assert check_report("Pool timeout 3.00 s and 500 sessions.", SOURCE) == []


def test_f6_headings_and_list_markers_ignored():
    md = "## 1. Summary\n## 3. Evidence\n1. line 2 refused\n2) pool size 5"
    assert check_report(md, SOURCE) == []


def hyp(i=1, lines=(2,), chunks=()):
    return Hypothesis(
        id=f"H{i}",
        cause="the database server stopped accepting connections",
        evidence_line_ids=list(lines),
        runbook_chunk_ids=list(chunks),
        confidence=0.8,
    )


def agg(*verdicts):
    kept = [
        (hyp(i), HypothesisVerdict(hypothesis_id=f"H{i}", verdict=v, reason="line 2"))
        for i, v in enumerate(verdicts, 1)
    ]
    return Aggregate(kept=kept, dropped=[])


CHUNKS = [
    RetrievedChunk("pg-conn-refused-01", "DB refused", "Start the database server again.", 0.7)
]
GOOD = (
    "## Summary\nDatabase connections were refused. Requests failed.\n## Most likely cause\n"
    "The database server stopped accepting connections (H1).\n## Evidence\nLine 2.\n"
    "## Suggested next steps\nStart the database server again.\n## Uncertainty\n"
    "Why it stopped is not shown."
)


def test_f7_dotted_dates_and_bgl_timestamps_checked_whole():
    """Week 12 run30 bug: verbatim BGL dates were split into '2005.06' and rejected."""
    src = (
        "L3: 1117838570 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-17.36.12.675872 "
        "R02-M1-N0-C:J12-U11 RAS KERNEL INFO generating core.2275 (build 1.2.3)"
    )
    md = "First error at 2005-06-03-17.36.12.675872 on 2005.06.03, build 1.2.3."
    assert check_report(md, src) == []
    # fragments and altered stamps are still caught, as whole tokens
    assert check_report("On 2005.06 at 17.36.", src) == [
        "number not in input: 2005.06",
        "number not in input: 17.36",
    ]
    assert check_report("At 2005-06-03-17.36.13.000000.", src) == [
        "timestamp not in input: 2005-06-03-17.36.13.000000"
    ]
    assert check_report("Build 1.2.4.", src) == ["number not in input: 1.2.4"]


def test_s1_input_marks_partial_and_has_only_kept_lines():
    src = scribe_input(BUNDLE, Category.dependency_failure, agg("partial"), CHUNKS)
    assert "H1 (partially supported)" in src and "[2] 2027-03-08T10:00:02Z" in src
    assert "[1]" not in src.split("<<<LOGS")[1] and "Start the database server again." in src


def test_s2_valid_report_passes():
    a = agg("supported")
    src = scribe_input(BUNDLE, Category.dependency_failure, a, CHUNKS)
    assert report_problems(GOOD, src, a) == []


def test_s3_missing_sections_and_no_cause_sentence():
    a = agg()
    src = scribe_input(BUNDLE, Category.dependency_failure, a, [])
    probs = report_problems("## Summary\nSomething happened.", src, a)
    assert any("missing sections" in p for p in probs) and any(NO_CAUSE in p for p in probs)


def test_s4_retry_then_pass():
    answers = ["## Summary\n99 failures.", GOOD]
    calls = []

    def llm(role, messages, schema, **kw):
        calls.append(messages)
        return answers.pop(0)

    run = run_scribe(BUNDLE, Category.dependency_failure, agg("supported"), CHUNKS, 0.95, llm=llm)
    assert run.report.source == "scribe" and run.report.attempts == 2
    assert "99" in calls[1][-1]["content"]


def test_s5_fails_twice_deterministic_report():
    run = run_scribe(
        BUNDLE,
        Category.dependency_failure,
        agg("supported"),
        CHUNKS,
        0.5,
        llm=lambda *a, **k: "Invented 77 errors.",
    )
    r = run.report
    assert r.source == "deterministic" and r.fact_check_violations and r.attempts == 2
    assert "77" not in r.markdown and "## Most likely cause" in r.markdown


def test_s6_deterministic_report_passes_its_own_checks():
    for a in (agg("supported", "partial"), agg()):
        src = scribe_input(BUNDLE, Category.network, a, CHUNKS)
        md = deterministic_report(BUNDLE, Category.network, a, CHUNKS)
        assert check_report(md, src) == []  # code-built report adds no new fact
        assert all(s in md for s in ("## Summary", "## Evidence", "## Uncertainty"))


def test_s7_severity_rule_and_title():
    assert severity(0.95, 12) == "critical" and severity(0.95, 2) == "high"
    assert severity(0.75, 2) == "medium" and severity(0.2, 50) == "low"
    assert ticket_title(Category.storage, agg("partial")).endswith("(partially supported)")
    assert "without a verified cause" in ticket_title(Category.unknown, agg())
