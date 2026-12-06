# Reliability of the ingest pipeline (Week 4: E0, E3)

## Design in one picture

```
client ──POST /v1/ingest──► API ──(1) INSERT batch + events, COMMIT──► Postgres
                             │
                             └─(2) enqueue process_batch(batch_id) ──► Redis (RQ queue "ingest")
                                                                         │
worker (RQ, forks a work horse per job) ◄────────────────────────────────┘
   process_batch: advisory lock → parse lines → template_id + processed_at in ONE transaction
sweeper thread (every 30 s): batches with processed_at IS NULL, older than 60 s, attempts < 4,
   whose job is not live → enqueue again
```

**Accepted vs processed.** A 202 means the batch is durably in Postgres ("accepted"). It is
"processed" when `ingest_batches.processed_at` is set. The database, not the queue, is the source
of truth for work still owed, so losing a queue entry can delay processing but never lose data.

**Delivery guarantee.** At-least-once delivery + an idempotent job = effectively once:
- a batch with `processed_at` set is skipped (checked again under the lock);
- the job only fills `template_id` on rows the API stored; it never inserts events, so a re-run
  cannot duplicate anything; `(source_id, idempotency_key)` is unique as a second safety net;
- `template_id` and `processed_at` commit together: a crash leaves "not processed" or "done".

**Retries and poison batches.** RQ `Retry(max=3, interval=[5, 30, 120])`; each start increments
`ingest_batches.attempts` in its own transaction; at 4 attempts the sweeper stops re-enqueuing
and `scripts/requeue_failed.py` lists the batch for a human (`--reset-poison` after a fix).

## Chaos results (E3), 2026-12-06, final build

Script: `python scripts/chaos_kill_worker.py --lines 50000 --mode worker|redis`. 50,000 real HDFS
lines in 50 batches of 1,000; the client resends a batch on network errors with the same
idempotency key. Checks from `scripts/verify_counts.py` on the run's source.

| Run | Failures injected | Accepted | Stored | Unprocessed | Count mismatches | Duplicates | All processed after |
|---|---|---|---|---|---|---|---|
| Worker kill | `docker compose kill worker` (SIGKILL) at 6.6 s, 16.8 s, 26.4 s, restarted 3–4 s later | 50,000 | 50,000 | 0 | 0 | 0 | 122.4 s |
| Redis restart | `docker compose restart redis` at 3.4 s and 6.9 s | 50,000 | 50,000 | 0 | 0 | 0 | 71.0 s |

Reports: `reports/reliability/chaos_worker.json`, `reports/reliability/chaos_redis.json`.
Recovery after a worker kill takes up to ~2 minutes by design: a job without a heartbeat for 90 s is
declared dead, and the sweeper runs every 30 s on batches older than 60 s.

## What the chaos tests found (and the fixes)

| # | Finding | Evidence | Fix | Regression test |
|---|---|---|---|---|
| 1 | The RQ worker forks a work horse per job; the horse inherited the parent's pooled Postgres connections (opened by the sweeper thread), so two processes spoke over one connection | worker log: `DuplicatePreparedStatement: prepared statement "_pg3_0" already exists`; the job only succeeded on retry | `os.register_at_fork(after_in_child=...)` disposes the inherited pool with `close=False` (SQLAlchemy "pooling with multiprocessing" guidance) | `tests/test_db.py::test_engine_pool_is_reset_in_forked_child` (Linux/CI), verified in the worker container |
| 2 | A job whose worker was SIGKILLed stays `started`; RQ marks it abandoned only during maintenance (every 600 s), and the sweeper treated `started` as live | first worker-kill run needed 110 s, with batches waiting on a dead job | the sweeper treats a `started` job with no heartbeat for > 90 s as dead | `tests/test_worker.py::test_w13_…` |
| 3 | On a Redis restart RQ's scheduler process dies (`Scheduler [PID 9] raised an exception … Connection closed by server`); retries scheduled meanwhile never move back to the queue until maintenance | first Redis run: 3 batches stuck for ~8 minutes (`status=scheduled`, due 10:54:51); total 491 s; recovered only after fix 3 was deployed | the sweeper treats a `scheduled` job more than 2 minutes overdue as stuck | `tests/test_worker.py::test_w14_…` |
| 4 | Redis without persistence would lose queued jobs on restart | design review | `redis-server --appendonly yes --appendfsync everysec` with a volume; the sweeper covers the last ≤ 1 s | chaos Redis run |

Before the fixes, both chaos runs still ended with 0 lost and 0 duplicates (idempotency and the
database as source of truth held), but recovery depended on retries and luck; after the fixes
recovery is bounded (≈ 2 minutes worst case) and every path is covered by a test.

## Remaining risks (accepted, with direction)

| Scenario | Why it can still hurt | Mitigation direction |
|---|---|---|
| Poison batch (always fails) | stays unprocessed after 4 attempts | listed by `scripts/requeue_failed.py`; alert on poison count > 0 in Week 15 monitoring |
| Postgres down | ingest fails with a 5xx: nothing is accepted, so nothing is lost, but clients must buffer | client-side retry with the same idempotency key (docs/API.md) |
| Single worker throughput | parsing is serialised by the advisory lock (one parser state) | measured in Week 15 load tests; shard parser state per source if needed |
| Clock skew between API and DB | sweeper ages use DB `created_at` vs worker clock | 60 s minimum age and 90 s heartbeat margin absorb normal skew; NTP on hosts |
| Job runs twice (RQ cleanup + sweeper both requeue) | extra CPU only | idempotent job returns `already_processed` (test W03) |
