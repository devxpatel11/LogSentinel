# TESTER review — week15_p0_tester_load (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 1299, "output_tokens": 1267, "seconds": 448, "evidence": ["tests/load/locustfile.py::\"\"\"Week 15::from __future__", "scripts/loadtest_report.py::\"\"\"Turn Locust::from __future__", "docs/PERFORMANCE.md::### TESTER review of the measurement protocol::## "]}

## Prompt

TASK: Define the load-test protocol and pass conditions.
INPUT: Ingest endpoint POST /v1/ingest (JSON body: source, idempotency_key, events[{ts, line}]; 202 = durably stored in Postgres, then queued for the worker); batches of 500 real HDFS lines; targets >= 1,000 lines/s for 5 minutes, p95 acknowledgement < 200 ms, zero loss. Hardware: laptop i7-13700H (14 cores / 20 threads), 16 GB RAM, Windows 11, Docker Desktop (WSL2, 8 GB limit); API in Docker with 1 uvicorn worker; the load generator (Locust) runs on the same laptop. Per-key rate limit 600 requests/minute. The draft protocol is in the evidence (tests/load/locustfile.py docstring and scripts/loadtest_report.py docstring), together with the Week 8 TESTER triage it follows.
CONSTRAINTS: Ramp-up, duration, concurrent clients, warm-up exclusion, what to record (p50, p95, p99, errors, CPU, memory), how to verify zero loss afterwards (row counts versus accepted counts), rejection condition. Locust task outline (VERIFY any API detail). Point out anything in the draft protocol that would make the numbers misleading.
OUTPUT: protocol, outline, rejection condition.
DONE-WHEN: two runs give comparable numbers.


## Output

# TESTER — Agent Card (test designer)

## ✅ Protocol

### 📌 Test Name: Ingest Load Test (P0)
### 📌 Setup:
- **Hardware**: Laptop i7-13700H (14 cores / 20 threads), 16 GB RAM, Windows 11, Docker Desktop (WSL2, 8 GB limit)
- **Environment**: Docker with 1 uvicorn worker, API running on `http://localhost:8000`
- **Load Generator**: Locust running on the same laptop
- **Data**: Real HDFS lines from `data/raw/HDFS_v1/HDFS.log`
- **Batch Size**: 500 lines per request
- **Rate Limit**: 600 requests/minute per key
- **Target**: >= 1,000 lines/s for 5 minutes, p95 < 200 ms, zero loss

### 📌 Steps:
1. Run Locust with the command: `locust -f tests/load/locustfile.py --headless -u 20 -r 5 -t 5m --host http://localhost:8000`
2. Wait for the test to complete
3. Run `scripts/loadtest_report.py` to generate the report
4. Check the report for the following metrics:
   - Throughput (lines/s)
   - p50, p95, p99 latency
   - Zero loss
   - CPU and memory usage
   - Drain time

### 📌 Expected Result:
- Throughput >= 1,000 lines/s
- p95 latency < 200 ms
- Zero loss
- CPU and memory usage within acceptable limits
- Drain time within acceptable limits

### 📌 Edge Cases:
1. **Ramp-up Time**: If the ramp-up time is too short, the system may not be fully warmed up, leading to misleading results.
2. **Concurrent Clients**: If the number of concurrent clients is too high, it may exceed the rate limit, leading to errors.
3. **Warm-up Exclusion**: If the warm-up period is not excluded, the initial requests may skew the results.
4. **Data Size**: If the data size is too small, the test may not be representative of real-world scenarios.
5. **System Load**: If the system load is too high, it may affect the performance of the API.

## 📌 Outline

### 📌 Test Name: Ingest Load Test (P0)
### 📌 Setup:
- **Hardware**: Laptop i7-13700H (14 cores / 20 threads), 16 GB RAM, Windows 11, Docker Desktop (WSL2, 8 GB limit)
- **Environment**: Docker with 1 uvicorn worker, API running on `http://localhost:8000`
- **Load Generator**: Locust running on the same laptop
- **Data**: Real HDFS lines from `data/raw/HDFS_v1/HDFS.log`
- **Batch Size**: 500 lines per request
- **Rate Limit**: 600 requests/minute per key
- **Target**: >= 1,000 lines/s for 5 minutes, p95 < 200 ms, zero loss

### 📌 Steps:
1. Run Locust with the command: `locust -f tests/load/locustfile.py --headless -u 20 -r 5 -t 5m --host http://localhost:8000`
2. Wait for the test to complete
3. Run `scripts/loadtest_report.py` to generate the report
4. Check the report for the following metrics:
   - Throughput (lines/s)
   - p50, p95, p99 latency
   - Zero loss
   - CPU and memory usage
   - Drain time

### 📌 Expected Result:
- Throughput >= 1,000 lines/s
- p95 latency < 200 ms
- Zero loss
- CPU and memory usage within acceptable limits
- Drain time within acceptable limits

### 📌 Edge Cases:
1. **Ramp-up Time**: If the ramp-up time is too short, the system may not be fully warmed up, leading to misleading results.
2. **Concurrent Clients**: If the number of concurrent clients is too high, it may exceed the rate limit, leading to errors.
3. **Warm-up Exclusion**: If the warm-up period is not excluded, the initial requests may skew the results.
4. **Data Size**: If the data size is too small, the test may not be representative of real-world scenarios.
5. **System Load**: If the system load is too high, it may affect the performance of the API.

## 🚫 Rejection Condition

The feature is not done if:
- Throughput < 1,000 lines/s
- p95 latency >= 200 ms
- Zero loss is not achieved
- CPU or memory usage exceeds acceptable limits
- Drain time is not within acceptable limits

## 📌 Pointing Out Issues in the Draft Protocol

1. **Ramp-up Time**: The draft protocol does not specify a ramp-up time, which could lead to misleading results if the system is not fully warmed up.
2. **Concurrent Clients**: The draft protocol uses 20 concurrent clients, which may exceed the rate limit of 600 requests/minute per key.
3. **Warm-up Exclusion**: The draft protocol does not exclude the warm-up period, which could skew the results.
4. **Data Size**: The draft protocol uses a fixed data size, which may not be representative of real-world scenarios.
5. **System Load**: The draft protocol does not account for system load, which could affect the performance of the API.

## 📌 DONE-WHEN

Two runs give comparable numbers.
