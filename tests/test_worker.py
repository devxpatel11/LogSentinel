"""E0: queue, worker job, sweeper and failed-job handling.

| ID  | Case                                               | Expected                                       |
|-----|----------------------------------------------------|------------------------------------------------|
| W01 | ingest stores events with batch_id and enqueues    | 202; job batch-<id> queued with 3 retries      |
| W02 | process_batch                                      | every event has a template_id; processed_at set|
| W03 | process_batch twice                                | 2nd = already_processed; counts and ids same   |
| W04 | unknown batch id                                   | status missing, no exception                   |
| W05 | crash in the middle of parsing                     | nothing committed; rerun completes the batch   |
| W06 | same lines in two batches, parser cache cleared    | same template ids (state reloaded from Postgres)|
| W07 | Redis down at ingest                               | still 202 (accepted); sweeper requeues it later|
| W08 | sweeper skips live jobs and poison batches         | live not duplicated; poison counted, not queued|
| W09 | 10,000 lines (10 batches): API reply time          | each reply well under 1 s; worker processes all|
| W10 | real RQ worker (burst) runs the job                | batch processed through Redis end to end       |
| W11 | failing job -> FailedJobRegistry -> requeue script | listed, requeued, then processed               |
| W12 | idempotent replay of an unprocessed batch          | no second job id, same ack                     |
| W13 | job STARTED by a dead worker (stale heartbeat)     | not live; the sweeper requeues it              |
| W14 | scheduled retry overdue (scheduler died)           | not live; the sweeper requeues it              |
| W15 | Redis fails during enqueue (worker: no breaker;    | False + warning, never raises; with a breaker  |
|     | API: breaker still closed)                         | the failure opens it, next enqueue skips Redis |
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import redis
from rq import SimpleWorker
from rq.job import Job
from rq.timeouts import TimerDeathPenalty
from sqlalchemy import select, text

from app.db.models import IngestBatch, LogEvent
from app.workers import jobs
from app.workers.jobs import process_batch
from app.workers.queue import BatchQueue, job_id_for
from app.workers.sweeper import sweep
from tests.api_fixtures import Api, build_api

TS = "2026-12-01T10:00:00Z"
LINES = [
    "PacketResponder 1 for block blk_38865049064139660 terminating",
    "PacketResponder 0 for block blk_-6952295868487656571 terminating",
    "Received block blk_3587508140051953248 of size 67108864 from /10.251.42.84",
    "Verification succeeded for blk_-4980916519894289629",
    "Received block blk_5402003568334525940 of size 67108864 from /10.251.214.112",
]


@pytest.fixture(autouse=True)
def _fresh_parser_cache():
    jobs.reset_parser_cache()
    yield
    jobs.reset_parser_cache()


@pytest.fixture()
def key(api: Api) -> str:
    return api.make_key()[1]


def ingest(api: Api, key: str, idem: str, lines: list[str] = LINES) -> str:
    body = {
        "source": "hdfs",
        "idempotency_key": idem,
        "events": [{"ts": TS, "line": ln} for ln in lines],
    }
    resp = api.client.post("/v1/ingest", json=body, headers={"X-API-Key": key})
    assert resp.status_code == 202, resp.text
    return resp.json()["batch_id"]


def templates_of(api: Api, batch_id: str) -> list[int | None]:
    with api.sessions() as db:
        return list(
            db.scalars(
                select(LogEvent.template_id)
                .where(LogEvent.batch_id == uuid.UUID(batch_id))
                .order_by(LogEvent.id)
            )
        )


def processed_at(api: Api, batch_id: str):
    with api.sessions() as db:
        return db.scalar(
            select(IngestBatch.processed_at).where(IngestBatch.id == uuid.UUID(batch_id))
        )


def queue_of(api: Api) -> BatchQueue:
    return api.app.state.batch_queue


def test_w01_ingest_enqueues(api: Api, key: str) -> None:
    bid = ingest(api, key, "w01")
    job = Job.fetch(job_id_for(bid), connection=queue_of(api).connection)
    assert job.args == (bid,)
    assert job.retries_left == 3 and job.retry_intervals == [5, 30, 120]
    assert templates_of(api, bid) == [None] * len(LINES)  # not parsed in the request
    assert processed_at(api, bid) is None


def test_w02_process_batch(api: Api, key: str) -> None:
    bid = ingest(api, key, "w02")
    result = process_batch(bid, sessions=api.sessions)
    assert result["status"] == "processed" and result["events"] == len(LINES)
    tids = templates_of(api, bid)
    assert all(t is not None for t in tids)
    assert tids[0] == tids[1] and tids[2] == tids[4]  # same template -> same id
    assert len(set(tids)) == 3
    assert processed_at(api, bid) is not None


def test_w03_double_run_is_harmless(api: Api, key: str) -> None:
    bid = ingest(api, key, "w03")
    process_batch(bid, sessions=api.sessions)
    before = (api.count("log_events"), api.count("templates"), templates_of(api, bid))
    again = process_batch(bid, sessions=api.sessions)
    assert again["status"] == "already_processed"
    assert (api.count("log_events"), api.count("templates"), templates_of(api, bid)) == before


def test_w04_unknown_batch(api: Api) -> None:
    assert process_batch(str(uuid.uuid4()), sessions=api.sessions)["status"] == "missing"


def test_w05_crash_mid_batch_then_rerun(
    api: Api, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = ingest(api, key, "w05")
    from app.ml.parser import LogParser

    real_parse, calls = LogParser.parse, {"n": 0}

    def flaky(self, line):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("simulated worker crash")
        return real_parse(self, line)

    monkeypatch.setattr(LogParser, "parse", flaky)
    with pytest.raises(RuntimeError):
        process_batch(bid, sessions=api.sessions)
    assert templates_of(api, bid) == [None] * len(LINES)  # all-or-nothing
    assert processed_at(api, bid) is None
    monkeypatch.setattr(LogParser, "parse", real_parse)
    jobs.reset_parser_cache()  # a restarted worker has no in-memory parser
    assert process_batch(bid, sessions=api.sessions)["status"] == "processed"
    assert all(templates_of(api, bid))
    with api.sessions() as db:
        assert db.scalar(select(IngestBatch.attempts).where(IngestBatch.id == uuid.UUID(bid))) == 2


def test_w06_template_ids_survive_worker_restart(api: Api, key: str) -> None:
    a = ingest(api, key, "w06a")
    process_batch(a, sessions=api.sessions)
    jobs.reset_parser_cache()  # new worker process
    b = ingest(api, key, "w06b")
    process_batch(b, sessions=api.sessions)
    assert templates_of(api, a) == templates_of(api, b)


def test_w07_redis_down_at_ingest_then_sweeper(
    api: Api, key: str, clean_db, test_db_url: str, redis_client: redis.Redis
) -> None:
    down = build_api(clean_db, test_db_url, redis_url="redis://127.0.0.1:1/15")
    t = time.perf_counter()
    bid = ingest(down, key, "w07")  # rate limiter fails open, enqueue fails: still accepted
    assert time.perf_counter() - t < 3
    q = queue_of(api)  # the healthy queue (Redis back)
    assert not q.is_live(bid)
    settings = api.app.state.settings
    result = sweep(api.sessions, q, settings, now=datetime.now(UTC) + timedelta(minutes=5))
    assert result["requeued"] == 1 and q.is_live(bid)


def test_w08_sweeper_skips_live_and_poison(api: Api, key: str) -> None:
    live = ingest(api, key, "w08a")  # enqueued by the API -> live
    poison = ingest(api, key, "w08b")
    settings = api.app.state.settings
    with api.sessions() as db:
        db.execute(
            text("UPDATE ingest_batches SET attempts = :n WHERE id = :id"),
            {"n": settings.job_max_attempts, "id": uuid.UUID(poison)},
        )
        db.commit()
    q = queue_of(api)
    q.queue.connection.delete(f"rq:job:{job_id_for(poison)}")  # its job is gone
    result = sweep(api.sessions, q, settings, now=datetime.now(UTC) + timedelta(minutes=5))
    assert result == {"pending": 2, "requeued": 0, "live": 1, "poison": 1, "enqueue_failed": 0}
    assert len(q.queue.get_job_ids()) == 2  # w08a and w08b from ingest; nothing added
    assert live


def test_w09_ten_thousand_lines_reply_fast(api: Api, key: str) -> None:
    lines = [
        f"Received block blk_{i} of size {i * 7} from /10.251.{i % 250}.{i % 200}"
        for i in range(1000)
    ]
    worst, ids = 0.0, []
    for b in range(10):
        t = time.perf_counter()
        ids.append(ingest(api, key, f"w09-{b}", lines))
        worst = max(worst, time.perf_counter() - t)
    assert worst < 1.0, f"slowest ingest reply {worst:.2f}s"
    for bid in ids:
        assert process_batch(bid, sessions=api.sessions)["events"] == 1000
    with api.sessions() as db:
        assert db.scalar(text("SELECT count(*) FROM log_events WHERE template_id IS NULL")) == 0
        assert (
            db.scalar(text("SELECT count(*) FROM ingest_batches WHERE processed_at IS NULL")) == 0
        )


def _burst_worker(api: Api) -> SimpleWorker:
    """SimpleWorker (no fork) with a timer-based timeout: runs on Windows and Linux."""
    q = queue_of(api)
    worker = SimpleWorker([q.queue], connection=q.connection)
    worker.death_penalty_class = TimerDeathPenalty
    return worker


def test_w10_real_rq_worker_processes_job(
    api: Api, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sessions = api.sessions
    real = jobs.process_batch
    monkeypatch.setattr(jobs, "process_batch", lambda b: real(b, sessions=sessions))
    bid = ingest(api, key, "w10")
    _burst_worker(api).work(burst=True)
    assert processed_at(api, bid) is not None and all(templates_of(api, bid))


def test_w11_failed_job_listed_and_requeued(
    api: Api, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts.requeue_failed as rf

    sessions = api.sessions
    real = jobs.process_batch

    def broken(b):  # type: ignore[no-untyped-def]
        raise ValueError("poison line")

    bid = ingest(api, key, "w11")
    q = queue_of(api)
    job = Job.fetch(job_id_for(bid), connection=q.connection)
    job.retries_left = 0  # fail at once instead of waiting for the retry schedule
    job.save()
    monkeypatch.setattr(jobs, "process_batch", broken)
    _burst_worker(api).work(burst=True)
    failed = rf.failed_jobs(q)
    assert [j for j, _ in failed] == [job_id_for(bid)] and "poison line" in failed[0][1]

    monkeypatch.setattr(jobs, "process_batch", lambda b: real(b, sessions=sessions))
    assert rf.requeue(q, [job_id_for(bid)]) == 1
    _burst_worker(api).work(burst=True)
    assert processed_at(api, bid) is not None
    assert rf.failed_jobs(q) == []


def test_w12_replay_does_not_enqueue_twice(api: Api, key: str) -> None:
    first = ingest(api, key, "w12")
    second = ingest(api, key, "w12")
    assert first == second
    assert queue_of(api).queue.get_job_ids() == [job_id_for(first)]


def test_w13_started_job_with_stale_heartbeat_is_requeued(api: Api, key: str) -> None:
    """A worker killed mid-job leaves the job STARTED; RQ notices only every 10 min (E3)."""
    from rq.job import JobStatus

    bid = ingest(api, key, "w13")
    q = queue_of(api)
    job = Job.fetch(job_id_for(bid), connection=q.connection)
    job.set_status(JobStatus.STARTED)
    old = datetime.now(UTC) - timedelta(minutes=3)
    job.started_at = old
    job.last_heartbeat = old
    job.save()
    q.queue.connection.delete(q.queue.key)  # the queue entry was popped by the dead worker
    assert q.is_live(bid) is False
    job.last_heartbeat = datetime.now(UTC)
    job.save()
    assert q.is_live(bid) is True  # fresh heartbeat: really running, leave it alone
    settings = api.app.state.settings
    later = datetime.now(UTC) + timedelta(minutes=5)
    assert sweep(api.sessions, q, settings, now=later)["requeued"] == 1


def test_w14_overdue_scheduled_retry_is_requeued(api: Api, key: str) -> None:
    """E3 finding: RQ's scheduler dies on a Redis restart, so a scheduled retry can stall."""
    from rq.registry import ScheduledJobRegistry

    bid = ingest(api, key, "w14")
    q = queue_of(api)
    job = Job.fetch(job_id_for(bid), connection=q.connection)
    q.queue.connection.delete(q.queue.key)
    due = datetime.now(UTC) + timedelta(seconds=30)
    ScheduledJobRegistry(queue=q.queue).schedule(job, due)
    job.set_status("scheduled")
    assert q.is_live(bid) is True  # due soon: the scheduler will handle it
    assert q.is_live(bid, now=due + timedelta(minutes=1)) is True
    assert q.is_live(bid, now=due + timedelta(minutes=3)) is False  # overdue: stuck
    settings = api.app.state.settings
    assert sweep(api.sessions, q, settings, now=due + timedelta(minutes=3))["requeued"] == 1
    assert job_id_for(bid) in q.queue.get_job_ids()


@pytest.mark.parametrize("with_breaker", [False, True], ids=["worker", "api"])
def test_w15_redis_error_during_enqueue(caplog, with_breaker: bool) -> None:
    """In the API the rate limiter usually trips the shared breaker first (W07); this is the path
    when Redis fails at the enqueue itself, and the worker's sweeper path (no breaker)."""
    import logging

    from app.core.breaker import Breaker
    from app.core.config import get_settings

    now = [100.0]
    breaker = Breaker(cooldown=5, clock=lambda: now[0]) if with_breaker else None
    down = redis.Redis.from_url("redis://127.0.0.1:1/15", socket_connect_timeout=0.5)
    q = BatchQueue(down, get_settings(), breaker=breaker)
    bid = uuid.uuid4()
    with caplog.at_level(logging.WARNING, logger="app.workers.queue"):
        assert q.enqueue(bid) is False
    msgs = [r.getMessage() for r in caplog.records]
    assert msgs == ["enqueue failed; the sweeper will pick the batch up"]
    if with_breaker:
        assert breaker is not None and not breaker.allow()  # open: the next call skips Redis
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.workers.queue"):
            assert q.enqueue(bid) is False
        assert caplog.records[0].getMessage().startswith("enqueue skipped")
