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
