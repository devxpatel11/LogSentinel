# Performance measurements

Every number: what, how measured, on what machine, when. Machine: i7-13700H, 16 GB RAM,
Windows 11, Docker Desktop (WSL2, 8 GB limit); API in Docker (1 uvicorn worker until Week 15, 4 since P0), Postgres
pgvector 0.8.7-pg19, Redis 8.

## Ingest baseline (C1, 2026-12-06)

Command: `python scripts/loadtest_ingest.py --lines 20000 --batch 500` (one client, sequential
requests, real HDFS lines cycled from the 2k sample, key auth + rate limiter + idempotency on).

| Metric | Value |
|------|------|
| Lines | 20,000 in 40 requests of 500 |
| Throughput | **4,888 lines/s** |
| Ack latency p50 / p95 / max | 43.6 / 71.4 / 2,145.6 ms |
| Status codes | 202 × 40 |

Notes:
- The max comes from the first request (cold connection pool and imports); p95 is the useful number.
- Week 15 target is ≥ 1,000 lines/s with concurrency (Locust). This baseline is single-client;
  re-measure under concurrency before claiming the target.
- What dominates cost: JSON parsing and validation of 500 events, the `INSERT ... ON CONFLICT`
  of the events (correction, Week 15: one statement per row through `executemany`, not a
  multi-row statement; replaced by one bulk statement in P0), and one commit per batch. Larger batches amortise the commit.
- Redaction (C2) is not active yet; re-measure after it is implemented, since regexes run per line.

## Parser throughput (D1/D2)

See docs/LOGS.md.

## End-to-end pipeline (I3, 2026-12-08)

Command: `python scripts/e2e_hdfs_slice.py --lines 500000` then `python scripts/perf_report.py`
(the block below is generated; raw numbers in `reports/perf/e2e_HDFS_500000.json`, profile in
`reports/perf/profile_<stage>.txt`). Stack: Compose on the laptop above; worker image with the
ML extras (Python 3.12, scikit-learn 1.9.1, torch 2.15.0 CPU); active models logreg v1 + lstm v1.
Throughput = lines of the slice / summed time of that stage over all batches (the stages run
in different processes, so the slowest one bounds the pipeline). Latency = per batch of 500.

The block below is the **repeat run (run 2, Week 8 gate check, 2026-12-08)**. Run 1 (2026-12-07)
is kept as `reports/perf/e2e_HDFS_500000_run1.json`, `..._run1_log.txt` and
`profile_score_run1.txt`; the two runs are compared under "Two runs of the same check" below.

<!-- I3-PERF:BEGIN -->
Run `40fb84f7` (2026-12-08T09:13:08Z): **500,000 HDFS lines** from the start of the test period (file line 9,012,316), 1,000 batches of 500, one sequential client, one worker. End-to-end wall clock 1,177 s (= 425 lines/s through all stages); 57,216 sessions, 114,432 anomaly_scores rows.

| Stage | Covers | Lines/s | Per batch p50 / p95 / max (ms) |
|---|---|---:|---|
| ingest (ack) | HTTP request -> 202, client side | 5,343 | 83.0 / 148.2 / 2,852.5 |
| sessionise | split + keys + session_events | 3,741 | 58.8 / 291.5 / 338.6 |
| parse | Drain3 template mining + checkpoint | 4,071 | 197.5 / 257.2 / 1,361.0 |
| parse job (total) | whole process_batch job | 1,196 | 411.4 / 474.1 / 1,663.9 |
| score: fetch | load whole sessions from Postgres | 8,027 | 53.0 / 90.8 / 359.5 |
| score: logreg | template match + predict | 9,537 | 43.9 / 90.8 / 162.0 |
| score: lstm | template match + LSTM forward | 2,138 | 233.0 / 297.5 / 361.4 |
| score: write | upsert anomaly_scores | 1,646 | 313.9 / 439.6 / 546.8 |
| score job (total) | whole score_sessions job | 766 | 636.5 / 892.4 / 1,106.5 |

Peak memory (222 `docker stats` samples): api 94 MiB, db 533 MiB, redis 29 MiB, worker 381 MiB.

Scoring re-reads every stored event of each touched session: 1,797,918 events scored per model for 500,000 ingested lines (3.6x).

**Slowest stage: score.** cProfile on 10,000 lines of this run (`reports/perf/profile_score.txt`): top own-time function **`builtin:0(<method 'sub' of 're.Pattern' objects>)`** (3.03 s, 9% of profiled time).

Validation of the run: no_failed_jobs PASS, every_row_tagged_with_active_version PASS, every_session_scored_by_every_model PASS, parity_logreg PASS, parity_lstm PASS, every_batch_scored PASS. Online = offline score on 14,765 complete blocks (max abs diff 0.0e+00). Decision model on those blocks: 251 TP / 0 FP / 1 FN (252 anomalous).

Before/after the model-preload fix (same 5,000-line smoke slice): score job 171 -> 766 lines/s here; see 'Bottleneck found and fixed' below.
<!-- I3-PERF:END -->

### Bottleneck found and fixed (I3)

1. **First run (5,000-line smoke): scoring at 171 lines/s, 10x slower than in-process.** Stage
   timers showed `score_logreg` 1.1 s and `score_lstm` 1.5 s per job in the worker versus 17 ms
   and 40 ms in a warm process. Cause: RQ's `Worker` forks a fresh work horse per job, so the
   in-memory model cache died with every job and each job re-imported torch/scikit-learn and
   reloaded both artefacts. **Fix:** `preload_models()` loads the active versions in the worker
   *parent* before forking (children inherit them copy-on-write) and refreshes them on every sweep
   (test S15). Result: 171 -> 1,687 lines/s on the same slice; 1,218 lines/s on 500,000 lines.
2. **Remaining bottleneck (run 1, 500,000 lines): the scoring job, 1,218 lines/s** (parse job
   1,554, ingest 7,851). cProfile of 20 real batches (`reports/perf/profile_score_run1.txt`, 15.5 s):
   * **~42 % writing `anomaly_scores`**: SQLAlchemy compiles one multi-row
     `INSERT ... ON CONFLICT` with ~2,800 rows x 6 parameters per batch (`_extend_values_for_
     multiparams` 3.6 s, 112k bind parameters), then waits for Postgres (`psycopg ... wait`, the
     top own-time function, 2.6 s). Per batch: write p95 350 ms.
   * **~32 % model scoring**: template matching of every stored line (regex masking 1.1 s,
     `TemplateMatcher` 2.2 s) and the LSTM forward pass (`torch.lstm` 0.9 s).
   * Both are multiplied by **re-scoring whole sessions**: an HDFS block receives events over
     hours, so each batch re-reads every stored event of the sessions it touches - 1.8 M events
     scored per model for 0.5 M ingested lines (3.6x).
3. **Not fixed now (Week 15 performance task), in order of expected gain:** (a) send the upsert
   as an executemany (one compiled statement, psycopg pipeline) instead of one giant VALUES
   statement; (b) store each event's template column in `session_events` once, so re-scoring
   skips regex masking and matching; (c) score a session only when it has been idle for N
   minutes or at most once per M batches, instead of on every touch.

Throughput vs latency: the pipeline's throughput is bounded by its slowest stage (scoring,
~1,200 lines/s) while ingest *latency* stays low (p95 131 ms per 500-line batch) because the API
only validates, inserts and enqueues; parsing and scoring happen asynchronously. The Week 15
target (>= 1,000 lines/s ingest, p95 < 200 ms) is met single-client for ingest; the worker keeps
up only at about 1,200 lines/s, so at a sustained 7,800 lines/s the queue would grow.

### TESTER review of the measurement protocol (I3, local qwen3:4b)

Review: `docs/agents/reviews/week08_i3_tester_perf.md` (verbatim). The model thought aloud in its
answer and hit the 3,500-token output cap before it finished the script outline, so only part
of it is usable. Triage:

| Point | Decision |
|---|---|
| Repeat each measurement (it proposes 5 runs) and report median, p95 and p99 of the per-request ack, not one run | **Accepted for Week 15.** The Week 8 number is a single run and is labelled as one; the Week 15 benchmark will run each configuration 5 times and report the median run with min-max |
| Exclude a warm-up (it proposes the first 100 requests) | **Accepted.** The first requests include connection setup and the first model load; Week 15 drops the first 20 batches (10,000 lines) from the latency statistics |
| Regression = p95 ack up by more than 10 % or rate down by more than 5 % against the stored baseline | **Accepted** as the Week 15 regression rule, measured on the same 500,000-line slice and the same hardware |
| Rejection: p95 ack >= 200 ms or ingest < 1,000 lines/s | **Accepted**; it is the Week 15 target already written above |
| Generate dummy lines | **Rejected.** The run replays real HDFS lines in their original order; synthetic lines would change the template mix and the scoring cost |
| "Baseline 610 lines/s ... ingest 7,851 lines/s seems high" | **Answered, not a defect.** 7,851 lines/s is how fast the API acknowledges (insert and enqueue only); 610 lines/s is 500,000 lines over the 820 s it took until every line was parsed, sessionised and scored. They measure different things, which is the throughput-vs-latency point above |

### Two runs of the same check (repeatability)

Same code, same 500,000-line slice, same empty dev database (`scripts/reset_dev_data.py`) and
worker restart before each run:

| | Run 1 (2026-12-07) | Run 2 (2026-12-08, gate check) |
|---|---:|---:|
| End-to-end wall clock | 820 s | 1,177 s |
| Ingest ack, lines/s (p95 per batch) | 7,851 (131 ms) | 5,343 (148 ms) |
| Parse job, lines/s | 1,554 | 1,196 |
| Score job, lines/s | 1,218 | 766 |
| cProfile of the same 20-batch scoring sample | 15.5 s | 32.3 s |
| Worker peak memory | 362 MiB | 381 MiB |
| All 6 validation checks | pass | pass |
| Online = offline scores (both models) | 14,765 / 14,765 blocks | 14,765 / 14,765 blocks |
| Decision model on complete blocks | 251 TP / 0 FP / 1 FN | 251 TP / 0 FP / 1 FN |

**Reading.** Every stage was 1.3-2x slower in run 2, including the API acknowledgement, which
does no model work, and the in-process profile of the identical sample took twice as long. A
code regression would slow the stage that changed, not all of them; this is the laptop being
busier (2.0 GB of 15.7 GB RAM free when run 2 started; free memory was not recorded for
run 1). The
results (scores, parity, TP/FP/FN) are identical, which is what the gate needs. The
conclusions hold in both runs: scoring is the slowest stage, writing `anomaly_scores` and
template matching dominate its profile (the top own-time function moved from `psycopg wait`
to regex `sub` because both are close and the machine was loaded), and the ingest p95 stays
under the 200 ms target. Lesson, adopted for Week 15 (see the TESTER triage above): one run is
not a benchmark on a shared laptop; report the median of 5 runs, with free memory recorded.

## Ingest under concurrent load (Week 15, P0, 2026-12-22)

**Protocol** (TESTER, triaged below). `tests/load/locustfile.py`: 20 Locust users, ramp-up
5 users/s, 5 minutes, each user posts one batch of 500 real HDFS lines every 4 s (0.25
requests/s per user, 5 requests/s = 2,500 lines/s offered in total), contiguous slices of
`HDFS.log` so no line is sent twice. The first 20 batches are excluded as warm-up.
`scripts/loadtest_report.py` reads Locust's per-request ledger and then checks Postgres:
every acknowledged batch exists under its idempotency key with the right count, its events
are all stored, and after the worker drains the queue the invariants of
`scripts/verify_counts.py` hold. Before each run: worker stopped, ingest tables emptied
(`scripts/reset_dev_data.py`), worker started. Recorded per run: throughput, p50/p95/p99/max,
error rate, lost lines, drain time, free RAM, `docker stats` every 5 s. **Rejection rule:**
a run fails if throughput < 1,000 lines/s, p95 >= 200 ms, or a single accepted line is
missing. Same machine as above, Docker Desktop VM with 20 CPUs and 8 GB; the load generator
runs on the same laptop.

Two paths were measured with the same locustfile and data: **host** (the masterbook command,
Locust on Windows -> Docker Desktop port forwarding -> API) and **network** (the same
locustfile in a `python:3.12-slim` + Locust 2.48.0 container on the compose network, no port
forwarding). Week 8 promised 5 runs per configuration on this shared laptop: the network path
has 5 runs, the host path 2 (the masterbook's two-run check), stated as a deviation.

### Before: 1 API process (run w15r1)

| Lines/s | p50 | p95 | p99 | max | Errors | Lost lines |
|---:|---:|---:|---:|---:|---:|---:|
| 2,503.7 | 508.2 ms | **660.5 ms** | 718.6 ms | 776.0 ms | 0 | 0 (742,500 accepted = stored) |

Throughput and zero loss passed; **p95 failed** (target < 200 ms). Container CPU medians: API
31 % (max 92 %), Postgres 27.5 %, worker 274 %; free RAM 4.6 GB.

### Profiling: what was slow

| Measurement | Result | What it says |
|---|---|---|
| Worker stopped, same Locust load (60 s) | p50 520 / p95 608 ms | the worker's database writes are not the cause |
| One client, sequential requests | p50 ~45 ms | one request alone is fast |
| 20 threads, staggered, 5 req/s | p50 48 / p95 79 ms | load spread over time is fast |
| Locust 5 users × 1 req/s (5 requests arrive together) | p50 490 ms | simultaneous requests queue |
| Server-side request durations (access log) | p50 433 / p95 597 ms | the delay is inside the API, not in Locust |
| 1 / 100 / 500 lines per request, 5 at once | 23 / 54-154 / 410 ms | cost grows with the work per request |
| `pg_stat_activity` during load | mostly `ClientRead` inside `INSERT INTO log_events` | Postgres was waiting for the API to send rows |
| Cost per 500-line batch in isolation | JSON 0.2 ms, validation 1.6 ms, hash 0.7 ms, **redaction 17.5-26 ms** | redaction is the largest piece of Python work |

**Cause 1: one process.** The API ran a single uvicorn process. The request handler is
synchronous (FastAPI runs it in a thread pool), so concurrent batches took turns on one
Python interpreter lock: five simultaneous 500-line batches finished one after another.
**Fix:** `WEB_CONCURRENCY` (default 4, `API_WORKERS` in `.env`) runs 4 uvicorn worker
processes; and redaction got cheaper without changing a single output (a literal pre-check
skips a regex when its trigger text such as `@`, `eyJ`, `lsk_` or `AKIA` is absent; the
IPv4 classifier is cached): 17.5 -> 9.7 ms per 500 lines, identical output on 200,007 HDFS
and 200,007 BGL lines. With 4 processes the UI login secret is shared through Redis, so a
session made on one process is valid on the others
(`tests/test_incidents_api.py::test_ui_session_survives_a_switch_of_api_process`).

**After fix 1** the full 5-minute runs still missed the target: p95 359.7 ms (host) and
397.2 / 362.7 ms (network) (`reports/perf/w15_intermediate/`; a third run is invalid because
the reset step deadlocked against the busy worker and left the old data in place, which is
why the reset now stops the worker first). Two more findings:

**Cause 2: one statement per row.** SQLAlchemy sent the single-row `INSERT ... VALUES` with
500 parameter sets through the driver's `executemany` (confirmed with a cursor-execute hook:
`executemany=True`, one-row statement), so Postgres received 500 statements per batch and
waited for each (`ClientRead`); under concurrency every send also waited for the interpreter
lock. (The C1 note above, "one multi-row statement", was wrong.) **Fix:** one
`INSERT ... SELECT FROM unnest(:ts, :lines, :keys) WITH ORDINALITY ... ORDER BY n` per batch,
the bulk-load pattern from the PostgreSQL "Populating a Database" guide; ids still follow the
line order (`tests/test_ingest.py::test_bulk_insert_keeps_line_order_and_fields`).

**Contributing: uneven connections.** Locust users keep their connection open, and the
kernel hands each new connection to whichever process accepts first: during a run one
process held 12 of the 20 connections, two held 4 and one none. Per-batch work had to be
cheap for this not to matter; it is now (below). Not changed: a load balancer in front of the
processes is a deployment choice (docs/DEPLOY.md, Week 16).

90-second check with the worker stopped, network path: p50/p95 **330 / 540 ms** before the
bulk insert, **78 / 110 ms** after.

### After: 4 processes, cheaper redaction, bulk insert (final runs)

| Run | Path | Lines/s | p50 | p95 | p99 | max | Errors | Lost | Drain | Free RAM |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| w15h1 | host | 2,508 | 81.0 | 173.6 | 220.9 | 285.3 | 0 | 0 | 284.5 s | 2.5 GB |
| w15h2 | host | 2,508 | 82.9 | 182.5 | 230.2 | 315.3 | 0 | 0 | 302.8 s | 2.5 GB |
| w15n1 | network | 2,508 | 86.9 | 189.5 | 244.9 | 488.6 | 0 | 0 | 301.9 s | 2.5 GB |
| w15n2 | network | 2,507 | 75.7 | 176.1 | 240.8 | 341.3 | 0 | 0 | 319.7 s | 2.5 GB |
| w15n3 | network | 2,508 | 77.3 | 171.9 | 217.8 | 330.6 | 0 | 0 | 318.5 s | 2.5 GB |
| w15n4 | network | 2,508 | 73.2 | 167.6 | 203.2 | 335.5 | 0 | 0 | 301.8 s | 2.5 GB |
| w15n5 | network | 2,508 | 67.4 | 148.2 | 227.9 | 360.1 | 0 | 0 | 303.6 s | 1.7 GB |

Latencies in ms. Every run: 1,465 (host) or 1,480 (network) steady requests, all `202`, 742,500-750,000 lines
accepted and the same number stored, all invariants pass after the drain.

| Summary (median of each metric, min-max) | Host (2 runs) | Network (5 runs) |
|---|---|---|
| Throughput | 2,508 lines/s | 2,508 lines/s (2,507-2,508) |
| p95 acknowledgement | **178 ms** (174-183) | **172 ms** (148-190) |
| p99 | 226 ms | 228 ms (203-245) |
| Zero loss | yes, both runs | yes, all 5 runs |
| p95 spread (max-min)/median | 5 % | 24 % |

**Verdict: all three targets met in all 7 runs.** Throughput is the offered rate (2,500
lines/s, 2.5× the 1,000 target); it says the API keeps up, not where it saturates (not
measured). Container CPU medians in the final runs: API 10-11 % (max 59 %), Postgres
20-22 %, worker 274-306 % (it parses, sessionises and scores at the same time). The worker
needed another 285-320 s after the load stopped to process the backlog: end-to-end
processing runs at about 1,250 lines/s, half the ingest rate (scoring is the slowest stage,
see I3). Acknowledgement does not wait for processing, so this does not affect p95, but a
sustained 2,500 lines/s would grow the queue. Margins are thin: the worst run's
p95 is 190 ms, so the 200 ms target holds with about 5 % headroom on this laptop.
Repeatability: the two host runs are within 5 %; the five network runs spread 24 % around
their median, slightly more than the masterbook's "about 20 %" between two runs (any two
consecutive network runs are within 10 %, except n4 -> n5 at 12 %). The host path is about 6 ms
slower at p95 (Docker Desktop's port forwarding is the only difference between the paths).

Reports: `reports/perf/report_<run>.json` (per run), `reports/perf/loadtest_summary_host.json`,
`reports/perf/loadtest_summary_network.json`, Locust ledgers `reports/perf/locust_<run>.json`.

**Gate re-run (P-CHECK, run w15check, host path, the masterbook command).** Same protocol:
2,507.8 lines/s, p50 93.0, p95 **187.9**, p99 240.6, max 385.9 ms, 0 errors, 0 lost (742,500
accepted = stored = processed; drain 306 s); all three targets met, the 8th run in a row to do
so. Locust's own whole-run table shows p99 2.1 s and max 2.4 s: those are exactly the 20 warm-up
batches (seq 0-19), sent while Locust opened its 20 connections to API processes that had been
idle for hours, just after the worker restart. So the first requests after an idle period can
take about 2 s; the steady state is unaffected. `reports/perf/report_w15check.json`, `locust_w15check.json`,
docs/checks/week15.txt.

### TESTER review of the protocol (P0, local qwen3:8b)

Verbatim: `docs/agents/reviews/week15_p0_tester_load.md` (1,299 prompt tokens, 448 s on CPU).

| TESTER point | Decision |
|---|---|
| "No ramp-up time specified" | **Rejected:** the command uses `-r 5` (all 20 users within 4 s) |
| "20 clients may exceed 600 requests/minute" | **Rejected:** 20 × 0.25 req/s = 300 requests/minute, half the limit; 0 responses were `429` |
| "Warm-up period not excluded" | **Rejected:** the first 20 batches are excluded (`--warmup 20`) |
| "Fixed data size may not be representative" | **Accepted as a limit:** batches are always 500 lines; real shippers send variable sizes |
| "System load could affect results" | **Accepted:** the load generator shares the laptop; free RAM and `docker stats` are recorded per run, and the network-path runs remove port forwarding |
| "CPU and memory within acceptable limits" as a rejection condition | **Recorded, not adopted:** no CPU target was set in the masterbook; the rejection rule stays the three targets, and CPU/memory are reported |

Known limits: one laptop runs the load generator and the system; throughput was measured at
the offered rate, not at saturation; the database starts empty each run (a full table and
larger indexes would be slower); fixed 500-line batches.
