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

<!-- I3-PERF:BEGIN -->
Run `28bd1480` (2026-12-07T22:07:13Z): **500,000 HDFS lines** from the start of the test period (file line 9,012,316), 1,000 batches of 500, one sequential client, one worker. End-to-end wall clock 820 s (= 610 lines/s through all stages); 57,216 sessions, 114,432 anomaly_scores rows.

| Stage | Covers | Lines/s | Per batch p50 / p95 / max (ms) |
|---|---|---:|---|
| ingest (ack) | HTTP request -> 202, client side | 7,851 | 48.8 / 131.3 / 2,335.7 |
| sessionise | split + keys + session_events | 3,166 | 200.4 / 251.1 / 455.2 |
| parse | Drain3 template mining + checkpoint | 23,523 | 8.3 / 179.0 / 251.9 |
| parse job (total) | whole process_batch job | 1,554 | 312.7 / 386.6 / 635.7 |
| score: fetch | load whole sessions from Postgres | 9,985 | 46.5 / 85.6 / 140.9 |
| score: logreg | template match + predict | 14,022 | 30.4 / 55.6 / 137.3 |
| score: lstm | template match + LSTM forward | 2,661 | 190.2 / 290.9 / 423.6 |
| score: write | upsert anomaly_scores | 3,661 | 57.8 / 350.3 / 563.4 |
| score job (total) | whole score_sessions job | 1,218 | 328.1 / 720.7 / 1,163.6 |

Peak memory (157 `docker stats` samples): api 92 MiB, db 553 MiB, redis 41 MiB, worker 362 MiB.

Scoring re-reads every stored event of each touched session: 1,797,147 events scored per model for 500,000 ingested lines (3.6x).

**Slowest stage: score.** cProfile on 10,000 lines of this run (`reports/perf/profile_score.txt`): top own-time function **`connection.py:479(wait)`** (2.65 s, 17% of profiled time).

Validation of the run: no_failed_jobs PASS, every_row_tagged_with_active_version PASS, every_session_scored_by_every_model PASS, parity_logreg PASS, parity_lstm PASS, every_batch_scored PASS. Online = offline score on 14,765 complete blocks (max abs diff 0.0e+00). Decision model on those blocks: 251 TP / 0 FP / 1 FN (252 anomalous).

Before/after the model-preload fix (same 5,000-line smoke slice): score job 171 -> 1,218 lines/s here; see 'Bottleneck found and fixed' below.
<!-- I3-PERF:END -->

### Bottleneck found and fixed (I3)

1. **First run (5,000-line smoke): scoring at 171 lines/s, 10x slower than in-process.** Stage
   timers showed `score_logreg` 1.1 s and `score_lstm` 1.5 s per job in the worker versus 17 ms
   and 40 ms in a warm process. Cause: RQ's `Worker` forks a fresh work horse per job, so the
   in-memory model cache died with every job and each job re-imported torch/scikit-learn and
   reloaded both artefacts. **Fix:** `preload_models()` loads the active versions in the worker
   *parent* before forking (children inherit them copy-on-write) and refreshes them on every sweep
   (test S15). Result: 171 -> 1,687 lines/s on the same slice; 1,218 lines/s on 500,000 lines.
2. **Remaining bottleneck (500,000 lines): the scoring job, 1,218 lines/s** (parse job 1,554,
   ingest 7,851). cProfile of 20 real batches (`reports/perf/profile_score.txt`, 15.5 s):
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
