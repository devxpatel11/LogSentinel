# TESTER review — week08_i3_tester_perf (local model, verbatim)

Run: {"model": "qwen3:4b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 3500}, "prompt_tokens": 1358, "output_tokens": 3500, "seconds": 684, "evidence": ["docs/PERFORMANCE.md::<!-- I3-PERF:BEGIN -->::<!-- I3-PERF:END -->"]}

## Prompt

TASK: Design a performance test plan for the pipeline.
INPUT: Stages: ingest (HTTP POST /v1/ingest, 500 lines per request, returns 202 after one INSERT and an enqueue), parse (RQ worker: Drain3 template mining), sessionise (header split, block-id extraction, session_events insert; inside the parse job), score (separate RQ job: re-reads every stored event of each touched session and scores it with logistic regression and an LSTM). Hardware: laptop, Intel i7-13700H (14 cores / 20 threads), 15.7 GB RAM, no GPU, Windows 11 with Docker Desktop (WSL2, 8 GB limit); API = 1 uvicorn process, worker = 1 RQ process (forks one work horse per job), Postgres 19, Redis 8. Week 15 targets: >= 1,000 lines/s ingest with p95 acknowledgement < 200 ms. First measurement (one sequential client, 500,000 HDFS lines): see the table below.
CONSTRAINTS: Specify what to measure, repetitions, warm-up exclusion, what to record (median, p95, max, memory), and what counts as a regression. A script outline using the standard library plus one HTTP client (name it). Rejection condition.
OUTPUT: plan, script outline, rejection condition.
DONE-WHEN: I can fill docs/PERFORMANCE.md from it.


## Output

We are designing a performance test plan for the LogSentinel pipeline. The goal is to achieve at least 1,000 lines per second ingest with p95 acknowledgement < 200 ms.

We have the following stages:
1. Ingest: HTTP POST /v1/ingest (500 lines per request, returns 202 after one INSERT and an enqueue)
2. Parse: RQ worker (Drain3 template mining)
3. Sessionise: inside the parse job (header split, block-id extraction, session_events insert)
4. Score: separate RQ job (re-reads every stored event of each touched session and scores with logistic regression and LSTM)

Hardware: laptop (Intel i7-13700H, 14 cores / 20 threads), 15.7 GB RAM, Windows 11 with Docker Desktop (WSL2, 8 GB limit). 
API: 1 uvicorn process, worker: 1 RQ process (forks one work horse per job), Postgres 19, Redis 8.

Week 15 targets: >= 1,000 lines/s ingest with p95 acknowledgement < 200 ms.

We have a baseline run (500,000 HDFS lines) that achieved 610 lines/s through all stages (with the slowest stage being score). The bottleneck was found to be in the `connection.py:479(wait)` function (2.65s, 17% of profiled time).

We are to design a test plan that:
- Specifies what to measure (median, p95, max, memory)
- Repetitions
- Warm-up exclusion
- What to record
- What counts as a regression

We also need a script outline (using standard library plus one HTTP client) and a rejection condition.

Rejection condition: We must define what result means the feature is not done.

We are to output:
- Plan
- Script outline (with name)
- Rejection condition

We are to write the plan in a way that I (the user) can fill `docs/PERFORMANCE.md` from it.

Let's break down:

1. **What to measure**: 
   - For the ingest stage: we care about the p95 of the ack (200 ms) and the lines per second (ingest rate).
   - For the entire pipeline: we want the end-to-end rate (lines per second) and the p95 of the end-to-end time (for the entire pipeline? but note: the requirement is for the ingest ack p95 < 200 ms). However, the problem states: "Week 15 targets: >= 1,000 lines/s ingest with p95 acknowledgement < 200 ms". So the key metric is the ingest ack (the HTTP 202 response) and the rate of lines per second (for the ingest stage).

   But note: the baseline run measured the entire pipeline (all stages) for 500,000 lines. We are testing for the ingest stage (the HTTP POST) and the requirement is about the ingest ack (the 202 response) and the rate of lines per second (for the ingest stage).

   However, the problem says: "First measurement (one sequential client, 500,000 HDFS lines)".

   We are to design a test that can be run to check if we meet the target.

2. **Repetitions**: We need to run the test multiple times to account for variance. Let's say 5 repetitions (with warm-up).

3. **Warm-up exclusion**: We exclude the first 10% of the runs (or 500 requests) to let the system stabilize.

4. **What to record**: 
   - For the ingest stage: 
        - Median, p95, p99 of the ack time (from the HTTP POST to the 202 response)
        - Lines per second (for the ingest stage: how many lines per second the client sends? but note: the requirement is for the ingest stage to have 1000 lines/s and p95 ack < 200 ms)

   However, note: the requirement says "ingest" (the HTTP POST) and the rate is 1000 lines/s. So we are measuring the rate of the client sending lines (but the client sends 500 lines per request). We have to be careful.

   The test will be: 
        - We send a client that sends 500 lines per request (so 1000 lines/s means 2 requests per second).

   We want to measure:
        - The time for each HTTP POST to return 202 (the ack time)
        - The rate of the client (how many lines per second)

   But note: the requirement is for the ingest stage to have 1000 lines/s. So we are measuring the rate of the client (the lines per second) and the ack time per request.

5. **What counts as a regression**: 
   - If the p95 ack time increases by more than 10% from the baseline (or if the rate drops by more than 5% from the baseline) then it's a regression.

   However, we have a baseline run (the 500,000 lines run) that achieved 7,851 lines/s for the ingest ack (p95 131.3 ms). We want to see if we can get to 1000 lines/s (with p95 < 200 ms). 

   But note: the baseline run was 610 lines/s through all stages (so the ingest rate was 7,851 lines/s? Wait, the table says: 
        ingest (ack): 7,851 lines/s

   So the baseline ingest rate (the rate at which the client sends lines) was 7,851 lines/s? But the requirement is 1000 lines/s. 

   Actually, the requirement is for the pipeline to handle 1000 lines/s. The baseline run was 500,000 lines (which is 610 lines/s through all stages). The ingest rate (the client sending lines) was 7,851 lines/s? That seems high. 

   Let me re-read: the table says "ingest (ack)" covers "HTTP request -> 202, client side" and the rate is 7,851 lines/s. But the client is sending 500 lines per request. So the client is sending 7,851 lines per second -> 15.7 requests per second? 

   However, the requirement is for the pipeline to handle 1000 lines/s. So we are testing if the pipeline can handle 1000 lines/s (meaning 2 requests per second, because 500 lines per request).

   We are going to run a test that sends 1000 lines per second (so 2 requests per second) and measure the ack time (p95 < 200 ms).

   But note: the baseline run was 500,000 lines (which is 1000 lines/s for 500 requests? Actually, 500,000 lines at 1000 lines/s would take 500 seconds). The baseline run took 820 seconds for 500,000 lines -> 500,000/820 ≈ 609 lines/s.

   So the baseline run was 609 lines/s (through all stages). We want to get to 1000 lines/s.

   The test plan should be: 
        - We want to measure the pipeline's ability to handle 1000 lines/s (so we send 1000 lines per second) and check the p95 ack time.

   However, the requirement says: "ingest" (the HTTP POST) and the p95 acknowledgement < 200 ms. So we are only concerned with the ingest stage (the HTTP POST) and the rate of the client (the lines per second).

   But note: the pipeline has multiple stages. The requirement is for the entire pipeline to be able to ingest at 1000 lines/s (with the ack p95 < 200 ms). 

   How do we test? We run a client that sends 1000 lines per second (so 2 requests per second) and measure the time for each HTTP POST to return 202.

   However, the baseline run (500,000 lines) was done with one sequential client (so one client sending 500,000 lines). We want to simulate a load of 1000 lines/s.

   Steps for the test:

   We will run a client that sends 500 lines per request (so 2 requests per second for 1000 lines/s). We want to measure the time for each HTTP POST to return 202 (the ack time). We also want to measure the rate (to ensure we are sending 1000 lines/s).

   But note: the requirement is for the pipeline to handle 1000 lines/s. So we are testing the pipeline at 1000 lines/s.

   We'll run the test for 10 minutes (600 seconds) to get a good sample.

   What to record:
        - For each request: the time from when the client sends the request to when it gets the 202 response (the ack time)
        - The total lines sent (to ensure we are at 1000 lines/s)

   However, the problem says: "First measurement (one sequential client, 500,000 HDFS lines)". So we are to design a test that can be run in the same way.

   We'll design a test that:
        - Sends 1000 lines per second (so 2 requests per second) for 600 seconds (to get 600,000 lines)
        - We record the ack time for each request (the time from the request to the 202 response)

   But note: the requirement is for the p95 of the ack time to be < 200 ms.

   We also want to check the rate: we want to make sure we are sending 1000 lines/s (so we can adjust the client to send exactly 1000 lines/s).

   However, the problem says: "Week 15 targets: >= 1,000 lines/s ingest with p95 acknowledgement < 200 ms". So we are testing for both.

   Plan:

   We will run a test that:
        - Uses a client that sends 500 lines per request (so 2 requests per second) for 600 seconds (to get 1,200,000 lines? but we don't want to go too high because of the baseline being 609 lines/s and we want to see if we can get to 1000 lines/s). Actually, we want to run for a time that gives us a good sample of the rate and the ack times.

        Alternatively, we can run for 10 minutes (600 seconds) and then check the rate and the ack times.

   Steps:

        1. Warm-up: run 100 requests (to let the system stabilize) -> exclude these from the results.
        2. Then run 600 requests (each with 500 lines) for 600 seconds? But we want to measure the rate: we want to send 1000 lines per second. So we can run a client that sends 2 requests per second for 600 seconds (so 1200 requests, 600,000 lines).

        However, the problem says: "repetitions". We'll do 5 repetitions (each repetition: warm-up + 600 requests).

        But note: the baseline run was 500,000 lines (which is 1000 requests? because 500 lines per request -> 1,000,000 lines? Wait, the baseline run says: 500,000 HDFS lines. So 500,000 lines -> 1000 requests (because 500 lines per request). 

        So the baseline run was 1000 requests (500,000 lines) in 820 seconds.

        We want to run a test that sends 1000 lines per second (so 2 requests per second) for 600 seconds (to get 1200 requests, 600,000 lines).

        We'll do 5 repetitions (each repetition: 600 requests with warm-up of 100 requests).

        What to record per repetition:
            - The ack times (in milliseconds) for each request (the time from the request to the 202 response)
            - The total lines sent (to check the rate)

        We want to compute for the entire test (all repetitions) the median, p95, p99 of the ack times (for the requests that are not in warm-up).

        Also, we want to check the rate: we want to see if the average rate is at least 1000 lines/s (with a confidence interval).

        But note: the requirement is for the pipeline to handle 1000 lines/s. So we are testing the pipeline at 1000 lines/s.

        However, the problem says: "First measurement (one sequential client, 500,000 HDFS lines)". So we are to design a test that can be run in the same way.

        We'll design a script that:

            - Uses the `requests` library (standard) for HTTP
            - Sends 500 lines per request (we'll generate a string of 500 lines, but note: the lines are from HDFS? we don't have the data, so we'll generate dummy lines)
            - We want to send 2 requests per second (so 1000 lines per second) for 600 seconds (to get 1200 requests, 600,000 lines)

        But note: the problem says: "Rejection condition". We must define what fails.

        Rejection condition: 
            - The p95 of the ack times (for the requests in the test) is >= 200 ms, OR
            - The average rate (lines per second) is < 1000 lines/s (with a 95% confidence interval that the true rate is below 1000 lines/s)

        However, the requirement is for the pipeline to handle 1000 lines/s. So if the p95 ack time is >= 200 ms, we fail.

        Also, we want to make sure the pipeline is handling 1000 lines/s. But note: the requirement says ">= 1,000 lines/s". So if the rate is below 1000 lines/s, we fail.

        But the problem says: "Week 15 targets: >= 1,000 lines/s ingest with p95 acknowledgement < 200 ms". So both conditions.

        We'll define:

            Rejection condition: 
                (a) The p95 of the ack times (for the requests in the test) >= 200 ms, OR
                (b) The average rate (lines per second) < 1000 lines/s (with a 95% confidence interval that the true rate is below 1000 lines/s)

        However, note: the baseline run was 7,851 lines/s for the ingest (ack) stage? That seems high. But the baseline run was 500,000 lines (which is 1000 requests) in 820 seconds ->
