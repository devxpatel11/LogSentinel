"""Worker process entry point (E0): ``python -m app.workers.main``.

Runs one RQ worker on the ``ingest`` queue with RQ's built-in scheduler (needed for retries with
an interval) plus a daemon thread that sweeps for unprocessed batches every
``SWEEP_INTERVAL_SECONDS``. The RQ ``Worker`` forks a work horse per job (Linux, i.e. the Docker
image); on Windows use ``--simple`` (``SimpleWorker``, no fork) for local experiments only.
"""

from __future__ import annotations

import argparse
import logging
import threading
import time

from rq import SimpleWorker, Worker

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.workers.queue import BatchQueue, make_queue_connection
from app.workers.sweeper import sweep

log = logging.getLogger("logsentinel.worker")


def _preload() -> None:
    """Load the active models in the parent so forked work horses inherit them (I3)."""
    if not get_settings().scoring_enabled:
        return
    try:
        from app.workers.scoring import preload_models

        loaded = preload_models()
        log.info("models preloaded", extra={"fields": {"models": loaded}})
    except Exception as exc:  # no models yet / artefact missing: jobs load (or fail) on their own
        log.warning("model preload failed", extra={"fields": {"error": str(exc)[:200]}})


def _sweep_forever(queue: BatchQueue, interval: int, stop: threading.Event) -> None:
    settings = get_settings()
    while not stop.wait(interval):
        try:
            sweep(get_sessionmaker(), queue, settings)
        except Exception as exc:  # never let the sweeper thread die (DB or Redis briefly down)
            log.warning("sweep failed", extra={"fields": {"error": type(exc).__name__}})
        _preload()  # cheap when nothing changed (one SELECT); picks up a new active version


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--burst", action="store_true", help="exit when the queue is empty")
    ap.add_argument("--simple", action="store_true", help="no fork (Windows / debugging)")
    ap.add_argument(
        "--analysis",
        action="store_true",
        help="serve the incident-analysis queue (LLM jobs) instead of ingest",
    )
    args = ap.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    connection = make_queue_connection(settings)
    for _ in range(30):  # wait for Redis on startup instead of crash-looping
        try:
            connection.ping()
            break
        except Exception:
            time.sleep(1)

    stop = threading.Event()
    worker_cls = SimpleWorker if args.simple else Worker
    if args.analysis:
        from rq import Queue

        from app.orchestrator.sweeper import sweep_incidents_forever

        rq_queue = Queue(settings.analysis_queue_name, connection=connection)
        threading.Thread(
            target=sweep_incidents_forever, args=(connection, stop), daemon=True
        ).start()
        if settings.incident_detection_enabled:  # Week 15: flagged sessions -> incidents
            from app.incidents.live import detect_forever

            threading.Thread(target=detect_forever, args=(connection, stop), daemon=True).start()
    else:
        queue = BatchQueue(connection, settings)
        _preload()  # before the first fork
        threading.Thread(
            target=_sweep_forever, args=(queue, settings.sweep_interval_seconds, stop), daemon=True
        ).start()
        rq_queue = queue.queue
    worker = worker_cls([rq_queue], connection=connection)
    log.info("worker starting", extra={"fields": {"queue": rq_queue.name}})
    try:
        worker.work(burst=args.burst, with_scheduler=True, logging_level=settings.log_level)
    finally:
        stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
