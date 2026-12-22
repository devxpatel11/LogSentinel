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


## Platform chaos tests (Week 15, P1, 2026-12-22)

Stack `lsw15` (4 API processes, the P0 build), host analysis worker for the LLM scenarios.
Each scenario records what a user or client sees, data loss, time to recover and any manual
step. Ingest scenarios use `scripts/chaos_kill_worker.py` (real HDFS lines, batches of 1,000,
the client resends a failed batch with the same idempotency key like a real shipper, then
`scripts/verify_counts.py` on the run's source); the LLM scenarios use `scripts/chaos_llm.py`
(dev-split benchmark bundles, never test-split ones).

| # | Scenario | What the client / user saw | Data loss | Recovery | Manual step |
|---|---|---|---|---|---|
| 1 | Redis stopped 60 s during ingest (400,000 lines) | all 400 batches `202` first time; ingest went on during the outage (median request 55 ms; one request per ~13 s took ~7.8 s) | none: 400,000 accepted = stored = processed, 0 duplicates | worker back ~10 s after Redis; sweeper enqueued the batches accepted during the outage; all processed 275 s after start (normal drain speed) | none |
| 2 | Postgres restarted twice during ingest and processing (200,000 lines) | 2 requests answered `503` + `Retry-After: 5`, resent with the same key, then `202` | none: 200,000 accepted = stored = processed, 0 duplicates | all processed 106 s after start | none |
| 3 | Ollama unreachable inside the DETECTIVE call (TCP relay closed 57.5 s after start; the user's Ollama itself was never stopped) | incident `fallback`, `llm_status` `unavailable`, the deterministic summary; trace `TRIAGE → ANALYSE → FALLBACK`, about 10 s after the cut (DETECTIVE: `APIConnectionError`) | none: the evidence bundle and SCOUT result are stored | with Ollama reachable again the next incident ran normally (`DONE`, 5/5 model calls ok, 863 s); the failed incident keeps its fallback report (no automatic re-analysis) | none |
| 4 | Analysis worker killed (no clean shutdown) about 5 s into the DETECTIVE call; a new worker started at once | incident stays `analysing` for 30 min, then completes | none; the killed worker left no partial result (0 DETECTIVE calls recorded from it) | the sweeper reclaimed the stale claim 1,810 s after the kill (`STALE_S` 1,800 s = 2 × the 900 s incident deadline, so a live analysis is never taken over); the analysis restarted from TRIAGE (SCOUT ran again) and ended `DONE` 831 s later | none |
| 5 | Postgres volume full during ingest (100,000 lines; throwaway project `lsdisk` whose volume is a 384 MB tmpfs, a ballast file left 25 MB free; ballast deleted 30 s after the first failure) | 20 requests answered `503` + `Retry-After: 5` (the API logged `DiskFull`), resent with the same key, then `202`; Postgres logged 65 "No space left on device" errors and stayed up (no PANIC, no restart) | none: 100,000 accepted = stored = processed, 0 duplicates | writes succeeded as soon as space was freed; all processed 57 s after start | delete the ballast (in real life: free or grow the disk); the stack itself needed nothing |

Raw results: `reports/reliability/chaos_{redis-down,postgres,low-disk}.json`,
`chaos_llm_{ollama-stop,worker-kill}.json`; the runs before the fixes below are kept in
`reports/reliability/w15_before_fix/`. `chaos_llm_worker-kill.json` was rebuilt from the
database (`incident_events`, `llm_calls`): the harness finished the run but crashed while deleting
its temporary directory (Windows still held the killed worker's log file) before writing the
file; the script now ignores clean-up errors. The worker log tails of that run were lost.

### What these tests found, and the fixes

| Found by | Problem | Fix | Before → after |
|---|---|---|---|
| 1 Redis down | every ingest request waited for Redis three times (rate limiter, enqueue, job status); each attempt failed only after a 3.9 s DNS lookup of the stopped container, so a request took 3.9–11.6 s and 4 requests hit the client's 10 s timeout | `app/core/breaker.py`: after one Redis failure the rate limiter and the queue skip Redis for 5 s (shared breaker; the limiter fails open, the batch is enqueued later by the sweeper) | 400k lines: ingest 88.9 s → 55.8 s, transport errors 4 → 0, all processed 316 s → 275 s |
| 2 Postgres restart | an unreachable database gave a generic `500 internal_error`, which a shipper may treat as permanent | `OperationalError` → `503 service_unavailable` + `Retry-After: 5` (`app/core/errors.py`); the client resends with the same key (idempotent) | 3 × `500` → 2 × `503` then `202`, 0 lost either way |
| 3 Ollama stop | live incident detection stalled for good: a load-test storm grouped 36,066 flagged sessions into one incident; one `VALUES` row per session (2 bind parameters each) passed PostgreSQL's 65,535-parameter limit, the transaction failed on every pass and the highest-score incident blocked all others | `app/incidents/live.py` links the sessions with one array parameter (`unnest`), like the ingest insert of P0; regression test with 33,000 sessions | detection pass: `OperationalError` every 60 s → incident created (36,066 sessions) |
| 1 / CRITIC #2 | the RQ worker exits when Redis disappears or refuses writes ("found an unhandled exception, quitting") | none in code: Docker `restart: unless-stopped` brings it back (~10 s after Redis returns; 8 failed restarts during the 60 s "Redis full" run). The host-run analysis worker of the dev setup has no such supervisor; the Week 16 production profile (`docker-compose.prod.yml`) runs it as a container with the same policy | documented limit |

The first Redis-down run is not in the table: its ingest ended (6.4 s) before the outage began
(7.2 s), and its 401 s processing time was inflated by scoring jobs left over from the load test
(`scripts/loadtest_report.py` waits until parsing is done, not scoring). It was repeated with
400,000 lines after the queue was empty.

### CRITIC review of the chaos plan, and its top three

`docs/agents/reviews/week15_p1_critic_chaos.md` (qwen3:8b, verbatim). Triage: the ranking is
usable; its "data loss" symptoms for slow Redis, duplicate delivery and poisoned messages do not
apply here, because the database, not the queue, records the work still owed (a lost or repeated
job delays or repeats work, never loses or doubles data: E0, W03, W13). Its top three were run:

| CRITIC # | Scenario as run | Result | Action |
|---|---|---|---|
| 1 slow Redis | Redis paused 1.5 s of every ~2 s (`CLIENT PAUSE`) for 60 s during 200,000 lines (`--mode redis-slow`) | all 200 batches `202`, 0 resends; ingest request median 57 ms, p95 161 ms, max 1.07 s (the 0.5 s socket timeout and the breaker cap the wait); 143 enqueues skipped and later done by the sweeper; all processed 157 s after start (~50 s later than without the stalls); 0 lost, 0 duplicates | none |
| 2 partial Redis failure | Redis full: `maxmemory 1mb` + `noeviction` for 60 s (reads work, writes refused) during 200,000 lines (`--mode redis-oom`) | all 200 batches `202`, 0 resends (rate limiter fails open, enqueue skipped); the worker crashed at start-up 8 times (`OutOfMemoryError` while registering) and Docker restarted it each time; all processed 183 s after start; 0 lost, 0 duplicates | documented (row 4 above) |
| 3 clock jumps | containers share the Docker VM's clock, so one container's clock cannot be moved; the case that can really happen here is the laptop resuming from sleep, which steps the VM clock forward. Checked per clock user: (a) ingest sweeper (worker clock vs heartbeat): a forward jump makes a live job look dead → a second delivery, already safe (advisory lock + `processed_at`, tests W03/W13); a backward jump only delays re-enqueuing; (b) rate limiter (wall-clock windows): at most one window more or one window stricter (new test `test_clock_jumps_change_the_limit_by_at_most_one_window`); (c) incident claim (database clock): a forward jump past `STALE_S` during a long DETECTIVE call handed the live analysis to a second worker. Reproduced in `tests/test_orchestrator.py::test_o20_clock_jump_reclaim_never_overwrites_the_newer_result`: the first worker crashed on a duplicate trace sequence number, and without that crash its late result would have overwritten the newer one | fixed: each trace step locks the incident row, takes the next sequence number from the table and is written only while the incident is `analysing`; the outcome is saved only while it is `analysing`, so the first finished analysis wins and the other returns `superseded`. Both guards mutation-checked (removing either fails the test) |

### Remaining risks found in Week 15

- A worker killed during an analysis delays that incident by 30 minutes (`STALE_S`). Lowering it
  would need a heartbeat during long model calls; accepted for a single-user tool.
- After a reclaim, the trace can hold two partial runs (the steps of the superseded worker before
  the newer one finished); the stored result is always one complete analysis.
- Low disk is reported (`503`) but not predicted: there is no free-space alert. A host monitor on
  the Postgres volume is the fix outside the application.
