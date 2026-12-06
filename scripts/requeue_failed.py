"""List and requeue failed ingest jobs (E0 step 4).

    python scripts/requeue_failed.py                 # list failed jobs and poison batches
    python scripts/requeue_failed.py --requeue-all   # requeue every failed job
    python scripts/requeue_failed.py --requeue JOB_ID
    python scripts/requeue_failed.py --reset-poison  # attempts=0 for poison batches, then enqueue

A job lands in RQ's FailedJobRegistry after its last retry. A batch whose ``attempts`` reached
JOB_MAX_ATTEMPTS is "poison": the sweeper stops requeuing it. Fix the cause first (read the
failure with --show), then requeue.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rq.registry import FailedJobRegistry  # noqa: E402
from sqlalchemy import select, update  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402
from app.db.models import IngestBatch  # noqa: E402
from app.workers.queue import BatchQueue, make_queue_connection  # noqa: E402


def failed_jobs(queue: BatchQueue) -> list[tuple[str, str]]:
    registry = FailedJobRegistry(queue=queue.queue)
    out = []
    for job_id in registry.get_job_ids():
        job = queue.queue.fetch_job(job_id)
        reason = ""
        result = job.latest_result() if job is not None else None
        if result is not None and result.exc_string:
            reason = result.exc_string.strip().splitlines()[-1][:160]
        out.append((job_id, reason))
    return out


def requeue(queue: BatchQueue, job_ids: list[str]) -> int:
    registry = FailedJobRegistry(queue=queue.queue)
    for job_id in job_ids:
        registry.requeue(job_id)
    return len(job_ids)


def poison_batches(sessions, settings: Settings) -> list[tuple[str, int]]:  # type: ignore[no-untyped-def]
    with sessions() as db:
        rows = db.execute(
            select(IngestBatch.id, IngestBatch.attempts).where(
                IngestBatch.processed_at.is_(None),
                IngestBatch.attempts >= settings.job_max_attempts,
            )
        ).all()
    return [(str(b), a) for b, a in rows]


def reset_poison(sessions, queue: BatchQueue, settings: Settings) -> int:  # type: ignore[no-untyped-def]
    batches = poison_batches(sessions, settings)
    with sessions() as db:
        for bid, _ in batches:
            db.execute(update(IngestBatch).where(IngestBatch.id == bid).values(attempts=0))
        db.commit()
    for bid, _ in batches:
        queue.enqueue(bid)
    return len(batches)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--requeue", metavar="JOB_ID", action="append", default=[])
    ap.add_argument("--requeue-all", action="store_true")
    ap.add_argument("--reset-poison", action="store_true")
    args = ap.parse_args(argv)

    from app.db.session import get_sessionmaker

    settings = get_settings()
    queue = BatchQueue(make_queue_connection(settings), settings)
    jobs = failed_jobs(queue)
    if args.requeue_all:
        print(f"requeued {requeue(queue, [j for j, _ in jobs])} failed job(s)")
    elif args.requeue:
        print(f"requeued {requeue(queue, args.requeue)} failed job(s)")
    elif args.reset_poison:
        print(f"reset and enqueued {reset_poison(get_sessionmaker(), queue, settings)} batch(es)")
    else:
        print(f"failed jobs: {len(jobs)}")
        for job_id, reason in jobs:
            print(f"  {job_id}  {reason}")
        poison = poison_batches(get_sessionmaker(), settings)
        print(f"poison batches (attempts >= {settings.job_max_attempts}): {len(poison)}")
        for bid, attempts in poison:
            print(f"  {bid}  attempts={attempts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
