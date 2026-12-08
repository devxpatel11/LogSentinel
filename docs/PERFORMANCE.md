# Performance measurements

Every number: what, how measured, on what machine, when. Machine: i7-13700H, 16 GB RAM,
Windows 11, Docker Desktop (WSL2, 8 GB limit); API in Docker (1 uvicorn worker), Postgres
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
- What dominates cost: JSON parsing and validation of 500 events, one `INSERT ... ON CONFLICT`
  multi-row statement, and one commit per batch. Larger batches amortise the commit.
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
