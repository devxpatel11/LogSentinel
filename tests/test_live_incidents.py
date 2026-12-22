"""Live incident detection (Week 15): flagged + settled sessions -> incidents, bounded, once each.

Real Postgres (the test database); no model is called: token counting is a simple estimate and
the analysis enqueue is recorded instead of sent to Redis.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.incidents.live import detect_incidents

RARE = "dfs.DataNode: Exception in receiveBlock for block <*> java.io.IOException: Connection reset"
COMMON = "dfs.DataNode: Receiving block <*> src: <*> dest: <*>"
OLD = timedelta(minutes=10)


def counter(s: str) -> int:
    return len(s) // 4 + 1


@pytest.fixture()
def live_db(clean_db):
    from sqlalchemy.orm import sessionmaker

    sessions = sessionmaker(bind=clean_db, expire_on_commit=False)
    with sessions() as db:
        db.execute(text("INSERT INTO api_keys (name, key_hash) VALUES ('t', repeat('a', 64))"))
        db.execute(text("INSERT INTO sources (name, api_key_id) VALUES ('hdfs-live', 1)"))
        db.execute(text("INSERT INTO templates (id, text, parser) VALUES (1, :c, 'drain3'), "
                        "(2, :r, 'drain3')"), {"c": COMMON, "r": RARE})  # fmt: skip
        db.execute(text(
            "INSERT INTO model_versions (name, version, path, artefact_sha256, data_hash, active) "
            "VALUES ('logreg', 1, 'logreg/v1/model.bin', repeat('b', 64), 'h', true), "
            "('logreg', 0, 'logreg/v0/model.bin', repeat('c', 64), 'h', false)"))  # fmt: skip
        db.commit()
    return sessions


_seq = iter(range(1, 10_000))


def add_session(sessions, key, *, score, flagged=True, age=OLD, start=None, rare=True, version=1):
    """A session of 3 events (2 common + 1 rare) received ``age`` ago, scored by ``version``."""
    start = start or datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    with sessions() as db:
        received = db.scalar(text("SELECT now()")) - age
        for i, tid in enumerate((1, 1, 2 if rare else 1)):
            n = next(_seq)
            line = f"081201 1000{i:02d} 1 INFO {COMMON if tid == 1 else RARE} {key} #{n}"
            eid = db.scalar(text(
                "INSERT INTO log_events (source_id, ts, raw_line, idempotency_key, received_at, "
                "template_id) VALUES (1, :ts, :l, :k, :r, :t) RETURNING id"),
                {"ts": start + timedelta(seconds=i), "l": line, "k": f"k{n}", "r": received,
                 "t": tid})  # fmt: skip
            db.execute(text("INSERT INTO session_events (session_key, event_id) VALUES (:s, :e)"),
                       {"s": key, "e": eid})  # fmt: skip
        db.execute(text(
            "INSERT INTO anomaly_scores (session_key, model_version_id, score, decision, n_events)"
            " VALUES (:s, :v, :sc, :d, 3)"), {"s": key, "v": version, "sc": score, "d": flagged})  # fmt: skip
        db.commit()


def run(sessions, **kw):
    queued: list[str] = []
    res = detect_incidents(sessions, count_tokens=counter, enqueue=queued.append, **kw)
    return res, queued


def test_flagged_settled_sessions_sharing_a_rare_template_form_one_incident_once(live_db):
    add_session(live_db, "blk_1", score=0.97)
    add_session(live_db, "blk_2", score=0.91, start=datetime(2026, 12, 1, 10, 3, tzinfo=UTC))
    res, queued = run(live_db)
    assert res.candidates == 2 and res.settled == 2 and len(res.created) == 1
    assert queued == res.created  # the analysis job is enqueued for the new incident
    with live_db() as db:
        inc = db.execute(text("SELECT id, source, status, n_sessions, max_score, bundle "
                              "FROM incidents")).one()  # fmt: skip
        members = db.scalars(text("SELECT session_key FROM incident_sessions ORDER BY 1")).all()
    assert inc.source == "hdfs-live" and inc.status == "pending" and inc.n_sessions == 2
    assert inc.max_score == pytest.approx(0.97) and members == ["blk_1", "blk_2"]
    assert any("Connection reset" in ln["text"] for ln in inc.bundle["lines"])  # the rare line
    again, queued2 = run(live_db)  # a second pass: the sessions belong to an incident already
    assert again.candidates == 0 and again.created == [] and queued2 == []


def test_unsettled_unflagged_and_inactive_model_sessions_are_not_incidents(live_db):
    add_session(live_db, "blk_new", score=0.95, age=timedelta(seconds=5))  # still receiving
    add_session(live_db, "blk_ok", score=0.10, flagged=False)  # decision model says normal
    add_session(live_db, "blk_old_model", score=0.99, version=2)  # only the INACTIVE version
    res, queued = run(live_db, quiet_s=120)
    assert res.candidates == 1 and res.settled == 0 and res.created == [] and queued == []
    later = datetime.now(UTC) + timedelta(minutes=5)  # once it has been quiet long enough
    res2, _ = run(live_db, quiet_s=120, now=later)
    assert res2.settled == 1 and len(res2.created) == 1


def test_each_pass_is_bounded_and_highest_scores_go_first(live_db):
    day = datetime(2026, 12, 1, tzinfo=UTC)
    for i, score in enumerate((0.80, 0.99, 0.90)):  # hours apart: three separate incidents
        add_session(live_db, f"blk_{i}", score=score, start=day + timedelta(hours=3 * i))
    first, _ = run(live_db, max_new=2)
    assert len(first.created) == 2
    with live_db() as db:
        scores = sorted(db.scalars(text("SELECT max_score FROM incidents")).all())
    assert scores == pytest.approx([0.90, 0.99])
    second, _ = run(live_db, max_new=2)
    assert len(second.created) == 1  # the remaining one, on the next pass


def test_detection_pauses_while_too_many_incidents_wait_for_analysis(live_db):
    add_session(live_db, "blk_1", score=0.97)
    add_session(live_db, "blk_2", score=0.95, start=datetime(2026, 12, 2, tzinfo=UTC))
    first, _ = run(live_db, max_pending=1)
    assert len(first.created) == 1  # room for one, then the cap is reached
    paused, queued = run(live_db, max_pending=1)
    assert paused.created == [] and queued == [] and "cap 1" in paused.skipped_reason
    with live_db() as db:
        db.execute(text("UPDATE incidents SET status = 'done'"))
        db.commit()
    resumed, _ = run(live_db, max_pending=1)
    assert len(resumed.created) == 1


def test_an_incident_larger_than_the_bind_parameter_limit_is_created(live_db):
    # Found in Week 15 chaos: a load-test storm grouped >32k flagged sessions into one incident;
    # one VALUES row per session (2 parameters each) passed PostgreSQL's 65,535-parameter limit,
    # the transaction failed on every pass and live detection stalled on that incident for good.
    n = 33_000
    with live_db() as db:
        db.execute(text(
            "WITH ev AS (INSERT INTO log_events (source_id, ts, raw_line, idempotency_key, "
            "received_at, template_id) SELECT 1, :t0 + make_interval(secs => g / 1000.0), "
            "'081201 100000 1 INFO ' || :r || ' blk_storm_' || g, 'storm:' || g, "
            "now() - interval '10 minutes', 2 FROM generate_series(1, :n) g "
            "RETURNING id, idempotency_key) "
            "INSERT INTO session_events (session_key, event_id) "
            "SELECT 'blk_storm_' || split_part(idempotency_key, ':', 2), id FROM ev"),
            {"t0": datetime(2026, 12, 3, tzinfo=UTC), "r": RARE, "n": n})  # fmt: skip
        db.execute(text(
            "INSERT INTO anomaly_scores (session_key, model_version_id, score, decision, n_events)"
            " SELECT 'blk_storm_' || g, 1, 0.9, true, 1 FROM generate_series(1, :n) g"),
            {"n": n})  # fmt: skip
        db.commit()
    res, queued = run(live_db)
    assert len(res.created) == 1 and queued == res.created
    with live_db() as db:
        assert db.scalar(text("SELECT count(*) FROM incident_sessions")) == n
        assert db.scalar(text("SELECT n_sessions FROM incidents")) == n


def test_one_source_cannot_fill_the_analysis_queue(live_db):
    # Week 15 P2 (own threat review): a holder of one ingest key could send high-scoring anomalies
    # until its incidents filled the whole pending cap and other sources waited hours (~15 min of
    # CPU per analysis). Each source may have at most max_pending_per_source incidents waiting.
    day = datetime(2026, 12, 1, tzinfo=UTC)
    for i in range(6):  # source 1 floods: six separate incidents, all scored higher
        add_session(live_db, f"blk_flood{i}", score=0.99, start=day + timedelta(hours=3 * i))
    add_session(live_db, "blk_other", score=0.70, start=day)
    with live_db() as db:
        db.execute(text("INSERT INTO sources (name, api_key_id) VALUES ('other-service', 1)"))
        db.execute(text(
            "UPDATE log_events SET source_id = 2 WHERE id IN "
            "(SELECT event_id FROM session_events WHERE session_key = 'blk_other')"))  # fmt: skip
        db.commit()
    first, _ = run(live_db, max_pending_per_source=3)
    with live_db() as db:
        per_source = dict(db.execute(text(
            "SELECT source, count(*) FROM incidents GROUP BY source")).all())  # fmt: skip
    assert per_source == {"hdfs-live": 3, "other-service": 1}
    again, _ = run(live_db, max_pending_per_source=3)
    assert again.created == []  # the flood waits until its incidents are analysed
    with live_db() as db:
        db.execute(text("UPDATE incidents SET status = 'done'"))
        db.commit()
    resumed, _ = run(live_db, max_pending_per_source=3)
    assert len(resumed.created) == 3


@pytest.mark.parametrize("analysis_enabled", [True, False])
def test_detection_thread_survives_a_failing_pass_and_passes_its_settings(
    monkeypatch, caplog, analysis_enabled
):
    """The analysis-worker thread: a failing pass is logged and the next one still runs (before
    the bind-parameter fix every pass failed, so this is the loop that must never die); the
    limits come from settings; enqueue is wired only when analysis is switched on."""
    import logging
    import threading

    from app.core.config import get_settings
    from app.db import session as db_session
    from app.incidents import live
    from app.llm import tokens
    from app.orchestrator import jobs

    passes: list[dict] = []

    def fake_detect(sessions, **kw):
        passes.append(kw)
        if len(passes) == 1:
            raise RuntimeError("number of parameters must be between 0 and 65535")

    queued: list[str] = []
    monkeypatch.setattr(live, "detect_incidents", fake_detect)
    monkeypatch.setattr(db_session, "get_sessionmaker", lambda: "sessions")
    monkeypatch.setattr(tokens, "token_counter", lambda: counter)
    monkeypatch.setattr(jobs, "enqueue_analysis", lambda i, connection: queued.append(i))
    monkeypatch.setenv("ANALYSIS_ENABLED", str(analysis_enabled).lower())
    monkeypatch.setenv("INCIDENT_MAX_PENDING_PER_SOURCE", "4")
    get_settings.cache_clear()

    class TwoPasses(threading.Event):
        n = 0

        def wait(self, timeout=None):
            self.n += 1
            return self.n > 2

    try:
        with caplog.at_level(logging.WARNING, logger="app.incidents.live"):
            live.detect_forever(object(), TwoPasses())
    finally:
        get_settings.cache_clear()
    assert len(passes) == 2  # the failure did not end the loop
    assert [r.getMessage() for r in caplog.records] == ["incident detection failed"]
    assert passes[1]["max_pending_per_source"] == 4 and passes[1]["count_tokens"] is counter
    if analysis_enabled:
        passes[1]["enqueue"]("inc-x")
        assert queued == ["inc-x"]
    else:
        assert passes[1]["enqueue"] is None
