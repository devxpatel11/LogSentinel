"""Orchestrator state machine (M2) with mocked agents (TESTER design, docs/ORCHESTRATOR.md).

Limits: 2 DETECTIVE retries after JUDGE rejection, 2 schema retries per call (SCOUT, DETECTIVE,
JUDGE), 1 SCRIBE retry, per-incident timeout (here 900 s on a fake clock).

| #   | Scenario                                   | Final state | LLM calls (scout+det+judge+scribe) |
|-----|--------------------------------------------|-------------|------------------------------------|
| O01 | happy path, 2 hypotheses                   | DONE        | 1+1+2+1 = 5                        |
| O02 | JUDGE rejects once, then accepts           | DONE        | 1+2+2+1 = 6                        |
| O03 | JUDGE rejects three times (designed: REPORT| DONE, "No   | 1+3+3+1 = 8                        |
|     | with nothing verified, never FALLBACK)     | verified")  |                                    |
| O04 | SCOUT always invalid                       | DONE        | 3+1+2+1 = 7 (category unknown)     |
| O05 | DETECTIVE timeout (LLMUnavailable)         | FALLBACK    | 1+1 = 2                            |
| O06 | SCRIBE fact check fails twice              | DONE        | 1+1+1+2 = 5, deterministic report  |
| O07 | Ollama unreachable at SCOUT                | FALLBACK    | 1                                  |
| O08 | DETECTIVE never cites validly              | DONE        | 1+3+0+1 = 5, nothing verified      |
| O09 | no runbook above the cut-off               | DONE        | prompt says "no relevant runbook"  |
| O10 | same incident enqueued twice (DB)          | DONE once   | second job: skipped, 0 calls       |
| O11 | illegal transition                         | raises      | -                                  |
| O12 | per-incident deadline passes after SCOUT   | FALLBACK    | 1                                  |
| O13 | retrieval raises                           | DONE        | analysed without runbooks          |
| O14 | JUDGE switched off (ablation)              | DONE        | no JUDGE call; all marked partial  |
| O15 | RAG switched off (ablation)                | DONE        | retriever never called             |
| O16 | DB run: events in order, llm_calls linked  | DONE        | trace TRIAGE..DONE stored          |
| O17 | real client, Ollama port closed (DB)       | FALLBACK    | llm_status unavailable, < 30 s     |
| O18 | SCRIBE off (Week 12 gate default)          | DONE        | 1+1+2+0 = 4, report built by code  |
| O19 | worker job follows SCRIBE_ENABLED          | DONE        | off: 0 SCRIBE calls; on: 1         |

O01-O17 run with ``use_scribe=True`` (the four-role pipeline they were written for); the runtime
default after the Week 12 gate is ``use_scribe=False`` (docs/GATE_W12.md), covered by O18-O19.
"""

from __future__ import annotations

import time

import pytest

from app.llm.client import LLMOutputError, LLMUnavailable
from app.llm.detective import NO_RUNBOOK
from app.llm.scribe import NO_CAUSE
from app.orchestrator.machine import (
    TRANSITIONS,
    Deps,
    IllegalTransition,
    Limits,
    ListRecorder,
    Orchestrator,
    State,
)
from app.rag.incident import RetrievedChunk
from app.schemas import DetectiveReply, JudgeReply, ScoutReply
from tests.test_detective import BUNDLE

SCOUT_OK = ScoutReply(category="dependency_failure", needs_analysis=True, key_line_ids=[2])
DET_OK = DetectiveReply.model_validate(
    {
        "hypotheses": [
            {
                "cause": "the database server stopped accepting connections",
                "evidence_line_ids": [2],
                "runbook_chunk_ids": ["pg-conn-refused-01"],
                "confidence": 0.8,
            },
            {
                "cause": "slow requests from an overloaded application",
                "evidence_line_ids": [3],
                "runbook_chunk_ids": [],
                "confidence": 0.2,
            },
        ]
    }
)
DET_ONE = DetectiveReply.model_validate({"hypotheses": [DET_OK.hypotheses[0].model_dump()]})
DET_BAD = DetectiveReply.model_validate(
    {
        "hypotheses": [
            {
                "cause": "cites a line that does not exist",
                "evidence_line_ids": [30],
                "runbook_chunk_ids": [],
                "confidence": 0.5,
            }
        ]
    }
)
SUP = JudgeReply(verdict="supported", reason="line 2 says Connection refused")
UNSUP = JudgeReply(verdict="unsupported", reason="the line does not say that")
REPORT = (
    "## Summary\nDatabase connections were refused. Requests failed.\n## Most likely cause\n"
    "The database server stopped accepting connections.\n## Evidence\nLine 2.\n"
    "## Suggested next steps\nStart the database server again.\n## Uncertainty\nWhy it stopped."
)
REPORT_NO_CAUSE = REPORT.replace(
    "The database server stopped accepting connections.", NO_CAUSE
).replace(
    "Line 2.", "No line was verified."
)  # "Line 2" would be an invented number here: no line reaches SCRIBE when nothing is verified
CHUNKS = [
    RetrievedChunk("pg-conn-refused-01", "DB refused", "Start the database server again.", 0.7)
]
INVALID = LLMOutputError("bad", raw="{}", errors=[{"loc": ["x"], "msg": "Field required"}])


class Script:
    """Answers per role, in order; the last answer repeats. Counts calls per role."""

    def __init__(self, **answers):
        self.answers = {k: list(v) if isinstance(v, list) else [v] for k, v in answers.items()}
        self.calls = {"scout": 0, "detective": 0, "judge": 0, "scribe": 0}
        self.messages = {k: [] for k in self.calls}

    def __call__(self, role, messages, schema, **kw):
        self.calls[role] += 1
        self.messages[role].append(messages)
        q = self.answers[role]
        a = q.pop(0) if len(q) > 1 else q[0]
        if isinstance(a, Exception):
            raise a
        return a

    def total(self):
        return sum(self.calls.values())


def script(**over):
    base = {"scout": SCOUT_OK, "detective": DET_OK, "judge": SUP, "scribe": REPORT}
    return Script(**(base | over))


def run(llm, retrieve=lambda q: CHUNKS, **deps):
    rec = ListRecorder()
    deps = {"use_scribe": True} | deps
    out = Orchestrator(Deps(llm=llm, retrieve=retrieve, **deps), Limits(), rec).run(BUNDLE, 0.95)
    return out, [e[1] for e in rec.events]


def test_o01_happy_path():
    llm = script()
    out, states = run(llm)
    assert out.state == State.DONE and out.llm_status == "ok"
    assert states == ["TRIAGE", "ANALYSE", "VERIFY", "REPORT", "DONE"]
    assert llm.calls == {"scout": 1, "detective": 1, "judge": 2, "scribe": 1}
    assert out.report.source == "scribe" and out.report.verified_cause
    assert out.report.severity == "high"  # set by code from max_score 0.95, 1 session


def test_o02_judge_rejects_once_then_accepts():
    llm = script(detective=DET_ONE, judge=[UNSUP, SUP])
    out, states = run(llm)
    assert states == ["TRIAGE", "ANALYSE", "VERIFY", "ANALYSE", "VERIFY", "REPORT", "DONE"]
    assert llm.total() == 6 and llm.calls["detective"] == 2
    assert "verifier" in llm.messages["detective"][1][-1]["content"]


def test_o03_judge_rejects_three_times():
    llm = script(detective=DET_ONE, judge=UNSUP, scribe=REPORT_NO_CAUSE)
    out, states = run(llm)
    assert out.state == State.DONE and states.count("ANALYSE") == 3
    assert llm.calls == {"scout": 1, "detective": 3, "judge": 3, "scribe": 1}
    assert not out.report.verified_cause and NO_CAUSE in out.report.markdown


def test_o04_scout_always_invalid():
    llm = script(scout=INVALID)
    out, _ = run(llm)
    assert out.state == State.DONE and out.scout.fallback and out.scout.category == "unknown"
    assert llm.calls["scout"] == 3 and llm.total() == 7


def test_o05_detective_timeout_falls_back():
    llm = script(detective=LLMUnavailable("detective: Timeout after 3 attempts"))
    out, states = run(llm)
    assert out.state == State.FALLBACK and out.llm_status == "unavailable"
    assert states[-1] == "FALLBACK" and llm.total() == 2
    assert "LLM analysis unavailable" in out.fallback_summary and out.scout is not None


def test_o06_scribe_fact_check_fails_twice():
    llm = script(scribe="Exactly 4242 requests failed.")
    out, _ = run(llm)
    assert out.state == State.DONE and out.report.source == "deterministic"
    assert llm.calls["scribe"] == 2 and "4242" not in out.report.markdown


def test_o07_ollama_unreachable():
    llm = script(scout=LLMUnavailable("scout: APIConnectionError after 3 attempts"))
    out, states = run(llm)
    assert out.state == State.FALLBACK and states == ["TRIAGE", "FALLBACK"]
    assert llm.total() == 1 and out.report is None


def test_o08_detective_never_valid():
    llm = script(detective=DET_BAD, scribe=REPORT_NO_CAUSE)
    out, states = run(llm)
    assert out.state == State.DONE and "VERIFY" not in states
    assert llm.calls == {"scout": 1, "detective": 3, "judge": 0, "scribe": 1}
    assert not out.report.verified_cause


def test_o09_no_runbook():
    llm = script()
    out, _ = run(llm, retrieve=lambda q: [])
    assert out.state == State.DONE and NO_RUNBOOK in llm.messages["detective"][0][1]["content"]


def test_o11_illegal_transition_raises():
    o = Orchestrator(Deps(llm=script()), Limits(), ListRecorder())
    from app.orchestrator.machine import Outcome

    out = Outcome()
    o._go(out, State.TRIAGE)
    with pytest.raises(IllegalTransition):
        o._go(out, State.DONE)
    assert all(not TRANSITIONS[s] for s in (State.DONE, State.FALLBACK))


def test_o12_deadline_after_scout():
    t = [0.0]

    def clock():
        return t[0]

    llm = script()
    orig = llm.__call__

    def slow(role, *a, **k):
        r = orig(role, *a, **k)
        t[0] += 1000  # SCOUT "took" 1000 s: past the 900 s deadline
        return r

    rec = ListRecorder()
    out = Orchestrator(Deps(llm=slow, retrieve=lambda q: CHUNKS, clock=clock), Limits(), rec).run(
        BUNDLE, 0.5
    )
    assert out.state == State.FALLBACK and "IncidentTimeout" in out.error and llm.total() == 1


def test_o13_retrieval_error_continues():
    def boom(q):
        raise ConnectionError("db down")

    out, _ = run(script(), retrieve=boom)
    assert out.state == State.DONE and out.chunks == []
    assert out.stats["retrieval_error"] == "ConnectionError"


def test_o14_judge_off():
    llm = script()
    out, states = run(llm, use_judge=False)
    assert "VERIFY" not in states and llm.calls["judge"] == 0
    assert all(v.verdict == "partial" for _, v in out.aggregate.kept)


def test_o15_rag_off():
    called = []
    out, _ = run(script(), retrieve=lambda q: called.append(q) or CHUNKS, use_rag=False)
    assert out.state == State.DONE and called == [] and out.chunks == []


# ---- with Postgres ---------------------------------------------------------------------------
@pytest.fixture()
def incident_db(clean_db, test_db_url):
    from sqlalchemy.orm import sessionmaker

    return sessionmaker(bind=clean_db, expire_on_commit=False)


def _store(sessions):
    from app.orchestrator.jobs import create_incident

    with sessions() as db:
        created = create_incident(db, BUNDLE, "demo", 0.95)
        again = create_incident(db, BUNDLE, "demo", 0.95)
        db.commit()
    assert created and not again


def test_o10_o16_db_run_once_with_trace(incident_db):
    from sqlalchemy import text

    from app.orchestrator.jobs import analyse_incident

    _store(incident_db)
    llm = script()
    first = analyse_incident(
        BUNDLE.incident_id,
        incident_db,
        Deps(llm=llm, retrieve=lambda q: CHUNKS, use_scribe=True),
        Limits(),
    )
    second = analyse_incident(
        BUNDLE.incident_id,
        incident_db,
        Deps(llm=llm, retrieve=lambda q: CHUNKS, use_scribe=True),
        Limits(),
    )
    assert first["status"] == "DONE" and second["status"] == "skipped" and llm.total() == 5
    with incident_db() as db:
        trace = db.execute(
            text(
                "SELECT seq, from_state, to_state FROM incident_events "
                "WHERE incident_id = :i ORDER BY seq"
            ),
            {"i": BUNDLE.incident_id},
        ).all()
        row = db.execute(
            text(
                "SELECT status, llm_status, category, severity, report_source, "
                "jsonb_array_length(verdicts) FROM incidents"
            )
        ).one()
    assert [(s, f, t) for s, f, t in trace] == [
        (1, None, "TRIAGE"),
        (2, "TRIAGE", "ANALYSE"),
        (3, "ANALYSE", "VERIFY"),
        (4, "VERIFY", "REPORT"),
        (5, "REPORT", "DONE"),
    ]
    assert tuple(row) == ("done", "ok", "dependency_failure", "high", "scribe", 2)


def test_o17_ollama_stopped_real_client(incident_db, monkeypatch):
    from sqlalchemy import text

    from app.orchestrator.jobs import analyse_incident

    monkeypatch.setenv("OLLAMA_API_BASE", "http://127.0.0.1:9")  # nothing listens on port 9
    _store(incident_db)
    from functools import partial

    import litellm  # noqa: F401

    from app.llm.client import call

    # The clock starts after the imports: call() imports litellm lazily, a one-time cost per
    # process (~20 s cold in a fresh venv on Windows, Week 16 fresh-clone check) that the
    # long-running worker pays once. What is timed is the fallback: on Windows each refused
    # connection takes ~2 s (Linux refuses at once), so 3 attempts take ~20 s here.
    t0 = time.perf_counter()

    llm = partial(call, sessions=incident_db)  # the real client, recording into the test DB
    res = analyse_incident(
        BUNDLE.incident_id,
        incident_db,
        Deps(llm=llm, retrieve=lambda q: []),
        Limits(incident_timeout_s=60),
    )
    secs = time.perf_counter() - t0
    print(f"fallback with Ollama stopped: {secs:.1f} s")
    assert res["status"] == "FALLBACK" and res["llm_status"] == "unavailable" and secs < 30
    with incident_db() as db:
        status, llm_status, summary = db.execute(
            text("SELECT status, llm_status, fallback_summary FROM incidents")
        ).one()
        calls = db.execute(
            text("SELECT count(*), bool_and(NOT ok), min(incident_id) FROM llm_calls")
        ).one()
    assert (status, llm_status) == ("fallback", "unavailable")
    assert "LLM analysis unavailable" in summary
    assert calls[0] == 1 and calls[1] and calls[2] == BUNDLE.incident_id


def test_o18_scribe_off_report_built_by_code():
    from app.llm.scribe import OFF_NOTE

    llm = script()
    out, trace = run(llm, use_scribe=False)
    assert out.state == State.DONE and trace[-2:] == ["REPORT", "DONE"]
    assert llm.calls == {"scout": 1, "detective": 1, "judge": 2, "scribe": 0}
    rep = out.report
    assert rep.source == "deterministic" and rep.attempts == 0 and rep.verified_cause
    assert rep.fact_check_violations == [] and OFF_NOTE in rep.markdown
    assert out.stats["scribe"] == {
        "enabled": False,
        "source": "deterministic",
        "attempts": 0,
        "violations": 0,
    }
    # every fact is copied from the verified hypotheses and the bundle, nothing typed by a model
    for h, _ in out.aggregate.kept:
        assert h.cause in rep.markdown and f"lines {sorted(h.evidence_line_ids)}" in rep.markdown
    assert BUNDLE.window_start.isoformat() in rep.markdown
    assert Deps().use_scribe is False  # the runtime default


def test_o19_worker_job_follows_scribe_setting(incident_db, monkeypatch):
    from sqlalchemy import text

    from app.core.config import get_settings
    from app.orchestrator import jobs
    from app.rag import incident

    class Index:
        retrieve = staticmethod(lambda q: CHUNKS)

        @classmethod
        def from_db(cls, sessions):
            return cls()

    monkeypatch.setattr(incident, "RunbookRetriever", Index)
    for enabled, scribe_calls, source in ((False, 0, "deterministic"), (True, 1, "scribe")):
        with incident_db() as db:
            db.execute(text("TRUNCATE incidents, incident_events CASCADE"))
            db.commit()
        _store(incident_db)
        llm = script()
        monkeypatch.setattr(jobs, "Deps", lambda llm=llm, **kw: Deps(llm=llm, **kw))
        monkeypatch.setenv("SCRIBE_ENABLED", str(enabled).lower())
        get_settings.cache_clear()
        try:
            res = jobs.analyse_incident(BUNDLE.incident_id, incident_db, None, Limits())
        finally:
            get_settings.cache_clear()
        assert res["status"] == "DONE" and llm.calls["scribe"] == scribe_calls
        with incident_db() as db:
            got = db.execute(text("SELECT report_source FROM incidents")).scalar_one()
        assert got == source


def test_o20_clock_jump_reclaim_never_overwrites_the_newer_result(incident_db):
    """CRITIC chaos #3 (Week 15): the database clock jumps forward past STALE_S while worker A
    is inside its DETECTIVE call (a laptop resuming from sleep steps the Docker VM clock). The
    sweeper's claim then hands the live analysis to worker B. B finishes first; A's late steps
    and outcome must not be written over B's finished incident, and no trace step may collide
    on its sequence number."""
    from sqlalchemy import text

    from app.orchestrator.jobs import STALE_S, analyse_incident

    _store(incident_db)
    b_result: dict = {}

    def jump_then_b(role, messages, schema, **kw):
        if role == "detective" and not b_result:
            with incident_db() as db:  # the clock jump, as the claim query sees it
                db.execute(
                    text("UPDATE incidents SET updated_at = now() - make_interval(secs => :s)"),
                    {"s": STALE_S + 60},
                )
                db.commit()
            b_deps = Deps(llm=script(), retrieve=lambda q: CHUNKS, use_scribe=True)
            b_result.update(analyse_incident(BUNDLE.incident_id, incident_db, b_deps, Limits()))
        return a_llm(role, messages, schema, **kw)

    a_llm = script(judge=UNSUP)  # A would end differently (JUDGE rejects): detectable
    a = analyse_incident(
        BUNDLE.incident_id,
        incident_db,
        Deps(llm=jump_then_b, retrieve=lambda q: CHUNKS, use_scribe=True),
        Limits(),
    )
    assert b_result["status"] == "DONE"
    assert a["status"] == "superseded"
    with incident_db() as db:
        trace = db.execute(
            text("SELECT seq, to_state FROM incident_events WHERE incident_id = :i ORDER BY seq"),
            {"i": BUNDLE.incident_id},
        ).all()
        row = db.execute(text("SELECT status, jsonb_array_length(verdicts) FROM incidents")).one()
    assert tuple(row) == ("done", 2)  # B's outcome (2 supported verdicts), not A's
    assert [s for s, _ in trace] == list(range(1, len(trace) + 1))  # no gaps, no collisions
    # A's first two steps, then B's whole run; nothing from A after B finished
    assert [t for _, t in trace] == [
        "TRIAGE", "ANALYSE", "TRIAGE", "ANALYSE", "VERIFY", "REPORT", "DONE"
    ]  # fmt: skip
