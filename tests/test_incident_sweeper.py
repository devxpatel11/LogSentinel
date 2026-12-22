"""Lost-job recovery for incident analysis (M2 sweeper), added in Week 15 P4 (coverage gaps).

| #   | Scenario                                             | Expected                                  |
|-----|------------------------------------------------------|-------------------------------------------|
| S01 | pending/analysing rows of different ages and a done  | only old pending and stale analysing rows |
| S02 | enqueue_analysis on a live Redis                     | one job analyse-<id>, right function/args |
| S03 | enqueue_analysis with Redis unreachable              | logged, never raised                      |
| S04 | one sweep pass, then a pass whose DB query fails     | lost rows enqueued; failure logged, loop  |
|     |                                                      | keeps running until stopped               |
| S05 | worker job when the runbook index cannot be loaded   | analysed without runbooks, DONE           |

The worker-kill chaos test (docs/RELIABILITY.md) exercised S01/S04 end to end; these tests pin
the behaviour without a 30-minute wait.
"""

from __future__ import annotations

import logging
import threading

import pytest
from sqlalchemy import text

from app.llm.detective import NO_RUNBOOK
from app.orchestrator.machine import Deps, Limits
from tests.test_detective import BUNDLE
from tests.test_orchestrator import script


@pytest.fixture()
def incident_db(clean_db, test_db_url):
    from sqlalchemy.orm import sessionmaker

    return sessionmaker(bind=clean_db, expire_on_commit=False)


def _add(sessions, inc_id: str, status: str, age_s: int) -> None:
    from app.orchestrator.jobs import create_incident

    with sessions() as db:
        assert create_incident(db, BUNDLE.model_copy(update={"incident_id": inc_id}), "demo", 0.9)
        db.execute(
            text(
                "UPDATE incidents SET status = :st, "
                "updated_at = now() - make_interval(secs => :a) WHERE id = :i"
            ),
            {"st": status, "a": age_s, "i": inc_id},
        )
        db.commit()


def test_s01_only_lost_incidents_are_found(incident_db):
    from app.orchestrator.jobs import STALE_S
    from app.orchestrator.sweeper import lost_incidents

    _add(incident_db, "inc-old-pending", "pending", 300)
    _add(incident_db, "inc-new-pending", "pending", 10)
    _add(incident_db, "inc-stale-analysing", "analysing", STALE_S + 60)
    _add(incident_db, "inc-live-analysing", "analysing", STALE_S - 60)
    _add(incident_db, "inc-old-done", "done", 10 * STALE_S)
    got = lost_incidents(incident_db)
    assert sorted(got) == ["inc-old-pending", "inc-stale-analysing"]


def test_s02_enqueue_analysis_puts_one_job_on_the_queue(redis_client):
    from rq import Queue
    from rq.job import Job

    from app.orchestrator.jobs import enqueue_analysis

    enqueue_analysis("inc-s02", connection=redis_client, queue_name="analysis-test")
    q = Queue("analysis-test", connection=redis_client)
    assert q.job_ids == ["analyse-inc-s02"]
    job = Job.fetch("analyse-inc-s02", connection=redis_client)
    assert job.func_name == "app.orchestrator.jobs.analyse_incident"
    assert job.args == ("inc-s02",) and job.retries_left == 1


def test_s03_enqueue_failure_is_logged_not_raised(caplog):
    import redis

    from app.orchestrator.jobs import enqueue_analysis

    down = redis.Redis.from_url("redis://127.0.0.1:1/15", socket_connect_timeout=0.5)
    with caplog.at_level(logging.WARNING, logger="app.orchestrator.jobs"):
        enqueue_analysis("inc-s03", connection=down, queue_name="analysis-test")
    assert any(r.getMessage() == "could not enqueue analysis" for r in caplog.records)


def test_s04_sweep_enqueues_lost_rows_and_survives_a_failing_pass(incident_db, monkeypatch, caplog):
    from app.db import session as db_session
    from app.orchestrator import sweeper

    _add(incident_db, "inc-s04", "pending", 300)
    calls = {"n": 0}

    def sessions_then_fail():
        calls["n"] += 1
        if calls["n"] == 2:
            raise ConnectionError("database restarting")
        return incident_db

    queued: list[str] = []
    monkeypatch.setattr(db_session, "get_sessionmaker", sessions_then_fail)
    monkeypatch.setattr(sweeper, "enqueue_analysis", lambda i, connection: queued.append(i))

    class ThreePasses(threading.Event):
        passes = 0

        def wait(self, timeout=None):
            self.passes += 1
            return self.passes > 3  # passes 1-3 run, then "stop" is set

    with caplog.at_level(logging.WARNING, logger="app.orchestrator.sweeper"):
        sweeper.sweep_incidents_forever(object(), ThreePasses(), interval=0)
    assert queued == ["inc-s04", "inc-s04"]  # pass 1 and pass 3; pass 2 failed
    assert [r.getMessage() for r in caplog.records] == ["incident sweep failed"]


def test_s05_missing_runbook_index_still_analyses(incident_db, monkeypatch):
    from app.orchestrator import jobs
    from app.rag import incident

    class NoIndex:
        @classmethod
        def from_db(cls, sessions):
            raise RuntimeError("no runbook embeddings stored")

    monkeypatch.setattr(incident, "RunbookRetriever", NoIndex)
    llm = script()
    monkeypatch.setattr(jobs, "Deps", lambda llm=llm, **kw: Deps(llm=llm, **kw))
    _add(incident_db, BUNDLE.incident_id, "pending", 0)
    res = jobs.analyse_incident(BUNDLE.incident_id, incident_db, None, Limits())
    assert res["status"] == "DONE"
    assert NO_RUNBOOK in llm.messages["detective"][0][1]["content"]
    with incident_db() as db:
        assert db.execute(text("SELECT status FROM incidents")).scalar_one() == "done"
