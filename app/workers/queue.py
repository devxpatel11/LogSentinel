"""Producer side of the ingest queue (E0): RQ on Redis.

The API calls ``BatchQueue.enqueue(batch_id)`` after the batch is committed. Enqueueing is
best-effort: if Redis is down the batch is still accepted (it is safely in Postgres with
``processed_at IS NULL``) and the sweeper (``app.workers.sweeper``) enqueues it later. So an
accepted batch is never lost, it can only be processed late.

Job ids are deterministic (``batch-<uuid>``), so the sweeper and the API never create two live jobs
for one batch; and process_batch is idempotent anyway, so a duplicate run would be harmless.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import redis
from rq import Queue, Retry
from rq.exceptions import DuplicateJobError
from rq.job import Job, JobStatus
from rq.registry import ScheduledJobRegistry

from app.core.breaker import Breaker
from app.core.config import Settings

log = logging.getLogger(__name__)

JOB_FUNC = "app.workers.jobs.process_batch"
LIVE_STATUSES = {JobStatus.QUEUED, JobStatus.STARTED, JobStatus.SCHEDULED, JobStatus.DEFERRED}
# RQ heartbeats a running job every 30 s (job_monitoring_interval). A STARTED job without a
# heartbeat for 90 s belongs to a dead worker; RQ itself only notices during maintenance (every
# 600 s), so the sweeper treats such a job as dead and requeues the batch (E3).
STALE_HEARTBEAT = timedelta(seconds=90)
# A retry is SCHEDULED until RQ's scheduler moves it back to the queue. The scheduler process dies
# when Redis restarts and RQ revives it only during maintenance (every 600 s) -- observed in E3.
# A scheduled job more than 2 minutes overdue is treated as stuck.
OVERDUE_SCHEDULE = timedelta(seconds=120)


def job_id_for(batch_id: uuid.UUID | str) -> str:
    return f"batch-{batch_id}"


class BatchQueue:
    def __init__(
        self, connection: redis.Redis, settings: Settings, breaker: Breaker | None = None
    ) -> None:
        self.connection = connection
        self.settings = settings
        self.breaker = breaker  # the API shares one with its rate limiter; the worker has none
        self.queue = Queue(settings.queue_name, connection=connection)

    def _retry(self) -> Retry:
        intervals = self.settings.job_retry_intervals
        return Retry(max=self.settings.job_max_attempts - 1, interval=intervals)

    def is_live(self, batch_id: uuid.UUID | str, now: datetime | None = None) -> bool:
        """True if a job for this batch is waiting, scheduled for a retry, or really running."""
        try:
            job = Job.fetch(job_id_for(batch_id), connection=self.connection)
        except Exception:  # NoSuchJobError, or an expired job hash
            return False
        status = job.get_status(refresh=False)
        now = now or datetime.now(UTC)
        if status == JobStatus.SCHEDULED:
            try:
                due = ScheduledJobRegistry(queue=self.queue).get_scheduled_time(job.id)
            except Exception:  # not in the registry: nobody will ever enqueue it
                return False
            return now - due <= OVERDUE_SCHEDULE
        if status == JobStatus.STARTED:
            beat = job.last_heartbeat or job.started_at
            if beat is not None:
                if beat.tzinfo is None:
                    beat = beat.replace(tzinfo=UTC)  # RQ stores naive UTC
                if now - beat > STALE_HEARTBEAT:
                    return False  # the worker that started it is gone
        return status in LIVE_STATUSES

    def enqueue(self, batch_id: uuid.UUID | str, now: datetime | None = None) -> bool:
        """Enqueue process_batch(batch_id). Returns False (and logs) instead of raising."""
        if self.breaker is not None and not self.breaker.allow():
            log.warning(
                "enqueue skipped (redis failed moments ago); the sweeper will pick the batch up",
                extra={"fields": {"batch_id": str(batch_id)}},
            )
            return False
        if self.is_live(batch_id, now):
            return True
        try:
            self.queue.enqueue_call(
                JOB_FUNC,
                args=(str(batch_id),),
                job_id=job_id_for(batch_id),
                timeout=self.settings.job_timeout_seconds,
                retry=self._retry(),
                result_ttl=3600,
                failure_ttl=7 * 24 * 3600,  # keep failed jobs a week for scripts/requeue_failed.py
            )
            return True
        except DuplicateJobError:
            return True
        except redis.RedisError as exc:
            if self.breaker is not None:
                self.breaker.failure()
            log.warning(
                "enqueue failed; the sweeper will pick the batch up",
                extra={"fields": {"batch_id": str(batch_id), "error": type(exc).__name__}},
            )
            return False


def make_queue_connection(settings: Settings, timeout: float = 5.0) -> redis.Redis:
    """RQ stores pickled job data, so the connection must return bytes (no decode_responses).

    The API passes a short timeout (a down Redis must not stall ingest); the worker a longer one.
    """
    return redis.Redis.from_url(
        settings.redis_url, socket_timeout=timeout, socket_connect_timeout=timeout
    )
