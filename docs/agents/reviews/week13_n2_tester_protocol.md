# TESTER review — week13_n2_tester_protocol (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 2397, "output_tokens": 1441, "seconds": 485, "evidence": ["docs/BENCHMARK.md::## 3. Protocol::", "benchmark/score.py::\"\"\"End-to-end::from __future__"]}

## Prompt

TASK: Write the protocol for running and scoring the 40-incident benchmark.
INPUT: 8 faults x 5 runs; dev = runs 1-2, test = runs 3-5; ground truth has category and an expected-cause sentence; DETECTIVE outputs free-text causes with citations. My current protocol (docs/BENCHMARK.md section 3) and the scoring code's rules are below.
CONSTRAINTS: Define top-1 and top-3 matches WITHOUT relying on an LLM judge alone: a per-fault keyword rubric I write in advance, plus my manual check of every case recorded in a CSV. Metrics: category accuracy, top-1 and top-3 match on the test set (n = 24) with Wilson 95% intervals, healthy-data false-positive rate, time to detection, time per incident. Rejection conditions. CSV columns. Point out anything in my protocol that is missing or ambiguous.
OUTPUT: protocol, rubric template, CSV columns, rejection conditions.
DONE-WHEN: I can score every incident by following it.


## Output

# Protocol for Running and Scoring the 40-incident Benchmark

## 1. Protocol

### 1.1 Runs
- Run `benchmark/run_all.py --faults all --runs 5` to generate 5 runs.
- For each run, the order of the 8 faults is shuffled.
- Each unit:
  1. Reset the stack (`down`, then `up -d --build`), wait until healthy.
  2. 5 minutes of normal traffic plus a random 0–60 s offset.
  3. Inject the fault, hold for 180 s, clean up, 60 s recovery.
  4. Stop the load generator and the app; save `app.log` and `gt.json` (fault, category, expected cause, start and end times).

### 1.2 Split
- Runs 1–2 = dev (16 incidents)
- Runs 3–5 = test (24 incidents)
- Nothing is tuned after looking at a test incident; anything changed after that is labelled post-hoc.

### 1.3 Detection
- Use `benchmark/detect.py` with the simple window detector (`app/ml/window_detector.py`) fitted on the first 30 healthy minutes only.
- A 30 s window is flagged when it has a template never seen in healthy data, more WARN/ERROR lines than the healthy maximum, or less than half the healthy median volume.
- Flagged windows within 2 minutes form one incident.
- A fault counts as detected when an incident has a flagged window between fault start and fault end + 60 s.

### 1.4 Analysis
- Use `benchmark/score.py` to run the Week 12 orchestrator with the models and prompts as committed at the end of Week 12.
- Docker is stopped during the LLM runs.
- Model outputs are stored per incident.
- Every table is rebuilt from the stored outputs by `python benchmark/score.py --report`.

## 2. Metrics

| Metric | Definition |
|---|---|
| Category Accuracy | SCOUT's category equals the fault's category |
| Top-1 Match | The first hypothesis a user would see matches the fault |
| Top-3 Match | Any of the (at most 3) hypotheses a user would see matches |
| Time per Incident | Wall time of the orchestrator (median, p90), Docker stopped |
| Time to Detection | End of the first flagged window − fault start |
| False-Positive Rate | Flagged windows per hour on healthy data never used for fitting: the second healthy half-hour, and the normal prefix of every run |

## 3. Match Criteria

- **Match = rubric + manual check.**
- The keyword rubric is applied automatically.
- Every presented hypothesis is checked by hand and recorded in `benchmark/manual_check.csv`.

## 4. CSV Columns

| Column | Meaning |
|---|---|
| split | which split (dev or test) |
| config | configuration used (full, no_rag, memory, etc.) |
| unit | which unit (e.g., db_down) |
| fault_id | unique identifier for the incident |
| rank | 1–3, position the user would see |
| cause | the hypothesis text, verbatim |
| rubric | yes/no from the keyword rubric |
| manual | yes/no from the reviewer: does the sentence name the injected cause (not only a symptom)? |
| note | reason whenever manual ≠ rubric |

## 5. Rejection Conditions

1. Fewer than 20 of the 24 test faults detected (then the root-cause numbers mostly measure detection).
2. A prompt, model, rubric, or detector rule changed after a test incident was seen (post-hoc).
3. More than 10% of test incidents end in FALLBACK for reasons outside the pipeline (Docker or Ollama restarted, laptop sleep).
4. Any fault whose injector did not show its effect in the logs (checked in `gt.json` + logs); such a unit is re-run with a new run number, never edited.

## 6. Rubric Template

| Fault | Keywords | Match Criteria |
|---|---|---|
| db_down | database server unavailable, connections refused, database connection failed | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "database server unavailable / connections refused") |
| cpu_overload | CPU usage high, CPU utilization high, CPU overload | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "CPU usage high") |
| memory_leak | memory usage high, memory leak, memory consumption high | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "memory usage high") |
| disk_full | disk space full, disk full, disk usage high | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "disk space full") |
| network_down | network connection failed, network down, network outage | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "network connection failed") |
| app_crash | application crash, application error, application failure | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "application crash") |
| config_error | configuration error, configuration wrong, configuration incorrect | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "configuration error") |
| auth_failure | authentication failure, authentication error, authentication incorrect | The hypothesis must name the injected mechanism or its direct effect at the component level (e.g., "authentication failure") |

## 7. Missing or Ambiguous Points

1. **Definition of "Would See"**: The definition of "would see" is not explicitly defined in the protocol. It should be clarified that "would see" refers to the hypotheses JUDGE kept (supported or partial) in DETECTIVE's rank order.
2. **Manual Check Bias**: The manual check is biased because the reviewer (Claude) knew the ground truth while checking. This should be noted in the protocol.
3. **False-Positive Rate Calculation**: The false-positive rate is calculated on the second healthy half-hour and the normal prefix of every run, but the exact method is not specified.
4. **Time to Detection**: The time to detection is defined as the end of the first flagged window minus the fault start, but the exact method of determining the first flagged window is not specified.
5. **Time per Incident**: The time per incident is defined as the wall time of the orchestrator (median, p90), but the exact method of calculating the wall time is not specified.

## 8. DONE-WHEN

I can score every incident by following it.
