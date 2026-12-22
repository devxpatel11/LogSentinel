"""Worker entry point ``python -m app.workers.main`` (Week 15 P4, coverage gap: 0% before).

| #   | Scenario                                          | Expected                                        |
|-----|---------------------------------------------------|-------------------------------------------------|
| M01 | ``--analysis --burst --simple``, one job on each  | only the analysis job runs; the incident sweeper|
|     | queue                                             | and live detection threads start                |
| M02 | default (ingest) ``--burst --simple``              | only the ingest job runs; models preloaded, the |
|     |                                                   | batch sweeper thread starts                     |
| M03 | the batch sweeper hits an error                   | logged, the loop keeps going until stopped      |

Real Redis (test database 15) and real RQ ``SimpleWorker``; the background loops are replaced by
recorders, because their own behaviour is tested elsewhere (test_incident_sweeper,
test_live_incidents, test_worker).
"""

from __future__ import annotations

import logging
import threading

import pytest
from rq import Queue

from tests.api_fixtures import redis_test_url


def double(x: int) -> int:
    return 2 * x


@pytest.fixture()
def worker_env(monkeypatch, redis_client):
    from app.core.config import get_settings

    monkeypatch.setenv("REDIS_URL", redis_test_url())
    monkeypatch.setenv("QUEUE_NAME", "ingest-main-test")
    monkeypatch.setenv("ANALYSIS_QUEUE_NAME", "analysis-main-test")
    get_settings.cache_clear()
    ingest = Queue("ingest-main-test", connection=redis_client)
    analysis = Queue("analysis-main-test", connection=redis_client)
    jobs = (ingest.enqueue(double, 1), analysis.enqueue(double, 2))
    yield jobs
    get_settings.cache_clear()


def _recorder(started: dict, name: str):
    def run(*args, **kw):
        started[name] = threading.current_thread().daemon

    return run


def test_m01_analysis_mode_serves_only_the_analysis_queue(worker_env, monkeypatch):
    from app.incidents import live
    from app.orchestrator import sweeper
    from app.workers import main as worker_main

    started: dict[str, bool] = {}
    monkeypatch.setattr(sweeper, "sweep_incidents_forever", _recorder(started, "incident sweep"))
    monkeypatch.setattr(live, "detect_forever", _recorder(started, "detect"))
    assert worker_main.main(["--analysis", "--burst", "--simple"]) == 0
    ingest_job, analysis_job = worker_env
    analysis_job.refresh()
    ingest_job.refresh()
    assert analysis_job.get_status() == "finished" and analysis_job.return_value() == 4
    assert ingest_job.get_status() == "queued"
    assert started == {"incident sweep": True, "detect": True}  # both as daemon threads


def test_m02_ingest_mode_preloads_and_serves_only_the_ingest_queue(worker_env, monkeypatch):
    from app.workers import main as worker_main

    started: dict[str, bool] = {}
    preloads: list[int] = []
    monkeypatch.setattr(worker_main, "_sweep_forever", _recorder(started, "batch sweep"))
    monkeypatch.setattr(worker_main, "_preload", lambda: preloads.append(1))
    assert worker_main.main(["--burst", "--simple"]) == 0
    ingest_job, analysis_job = worker_env
    ingest_job.refresh()
    analysis_job.refresh()
    assert ingest_job.get_status() == "finished" and ingest_job.return_value() == 2
    assert analysis_job.get_status() == "queued"
    assert started == {"batch sweep": True} and preloads == [1]


def test_m03_batch_sweeper_logs_a_failure_and_keeps_going(monkeypatch, caplog):
    from app.workers import main as worker_main

    calls = {"n": 0}

    def sweep(sessions, queue, settings):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("redis restarting")

    monkeypatch.setattr(worker_main, "sweep", sweep)
    monkeypatch.setattr(worker_main, "get_sessionmaker", lambda: "sessions")
    monkeypatch.setattr(worker_main, "_preload", lambda: None)

    class TwoPasses(threading.Event):
        n = 0

        def wait(self, timeout=None):
            self.n += 1
            return self.n > 2

    with caplog.at_level(logging.WARNING, logger="logsentinel.worker"):
        worker_main._sweep_forever(object(), 0, TwoPasses())
    assert calls["n"] == 2
    assert [r.getMessage() for r in caplog.records] == ["sweep failed"]
