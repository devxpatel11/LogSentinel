# LLM benchmark (J3)

<!-- BENCH:BEGIN -->
Measured 2026-12-09 on the laptop in docs/HARDWARE.md (CPU only), Docker stopped (checked during the run except for detective, judge, scout, which only had the start check). 30 fixed prompts per role, one call per prompt and temperature, after one excluded warm-up. Command: `python scripts/llm_bench.py --out docs/LLM_BENCH.md`; raw numbers: `reports/llm/bench.json`.

| Role | Model | Temp | Median s | p95 s | p95 with retries s | Output tok/s | Prompt tok/s | TTFT median s | Schema-valid 1st try | Schema-valid after <= 2 retries [95% CI] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| scout | llama3.2:3b | 0.0 | 7.2 | 8.5 | 8.5 | 14.3 | 108 | 3.2 | 100% | **100%** [89%, 100%] |
| scout | llama3.2:3b | 0.0 | 7.1 | 8.6 | 8.6 | 14.4 | 108 | 3.2 | 100% | **100%** [89%, 100%] |
| detective | qwen3:8b | 0.0 | 33.2 | 35.8 | 35.8 | 6.0 | 37 | 23.6 | 100% | **100%** [89%, 100%] |
| detective | qwen3:8b | 0.2 | 33.5 | 35.5 | 35.5 | 6.0 | 37 | 23.9 | 100% | **100%** [89%, 100%] |
| judge | gemma3:4b | 0.0 | 20.1 | 24.0 | 24.0 | 11.1 | 77 | 13.4 | 100% | **100%** [89%, 100%] |
| judge | gemma3:4b | 0.0 | 19.9 | 24.2 | 24.2 | 11.1 | 77 | 13.4 | 100% | **100%** [89%, 100%] |
| scribe | phi4-mini | 0.0 | 17.9 | 24.8 | 24.8 | 8.3 | 85 | 9.9 | 100% | **100%** [89%, 100%] |
| scribe | phi4-mini | 0.3 | 16.2 | 23.2 | 23.2 | 9.1 | 95 | 8.9 | 100% | **100%** [89%, 100%] |

Calls that failed at the transport level (counted as not schema-valid): none.

| Role | Cold call s (load s) | Size in RAM (`ollama ps`) | Free RAM before / after GB | Page file before / after MB |
|---|---|---|---|---|
| scout | 11.7 (4.9) | 2.6 GB | 5.8 / 2.41 | 3153.0 / 2634.0 |
| detective | 37.1 (12.3) | 6.7 GB | 5.67 / 6.96 | 2635.0 / 2206.0 |
| judge | 26.4 (8.1) | 3.1 GB | 7.0 / 5.98 | 2206.0 / 2050.0 |
| scribe | 19.2 (5.5) | 3.7 GB | 5.14 / 6.33 | 1194.0 / 985.0 |

Pipeline (scout -> detective -> judge -> scribe, configured keep_alive, role temperatures), 3 excerpts:

- run 1: **104.0 s** total: scout 11.9 s (load 6.1 s), detective 49.92 s (load 28.41 s), judge 19.89 s (load 8.42 s), scribe 15.68 s (load 7.01 s)
- run 2: **103.3 s** total: scout 7.13 s (load 0.02 s), detective 40.3 s (load 14.48 s), judge 30.02 s (load 8.39 s), scribe 17.03 s (load 6.69 s)
- run 3: **91.4 s** total: scout 6.59 s (load 0.02 s), detective 34.39 s (load 11.69 s), judge 24.42 s (load 8.07 s), scribe 19.95 s (load 7.06 s)

Rejection rules: schema-valid after <= 2 retries < 90%, or p95 > 120 s. No role rejected.
<!-- BENCH:END -->

## How to read the table

* **Median / p95** are wall-clock seconds for one call measured from the client, including the
  retries a role needed (none were needed in the runs above). p95 = the time 95% of calls stay
  under; with 30 calls per row it is close to the slowest call, so treat it as "the bad case".
* **Output tok/s** is how fast the model writes; **prompt tok/s** how fast it reads; **TTFT**
  (time to first token) ≈ load + reading the prompt.
* **Schema-valid** = the reply parsed as JSON and passed the Pydantic model of that role. 30/30
  gives a 95% Wilson interval of [89%, 100%]: 30 prompts can show a role is *at least* about
  89% reliable, not that it is perfect.
* The prompts are tiny (5 log lines, a 2-4 field JSON answer: 180-320 prompt tokens). Real
  SCOUT bundles are up to 1,500 tokens and DETECTIVE prompts will be longer, so these are
  **lower bounds** on real latency (SCOUT on real bundles: docs/SCOUT.md, median 8.2 s).

## Runs, and why two were discarded

| Run | Date (UTC) | What happened | Kept? |
|---|---|---|---|
| 1 | 2026-12-08 | Same 30 prompts sent twice in a row to a loaded model; the second pass was answered from Ollama's prompt cache (SCOUT time to first token 2.5 s → 0.1 s). Free RAM fell to 0.76 GB and the page file grew 2.3 GB during JUDGE because other models were still loaded. | No: `reports/llm/bench_run1_cache_contaminated.json` |
| 2 | 2026-12-08 | One SCRIBE request stalled inside Ollama for 1 h 2 min; the client timed out, but Ollama kept working on it and every later request queued behind it. | No: the script now unloads all models after a timeout and saves after each role (`--resume`) |
| 3 | 2026-12-08 | Clean (Docker stopped, models unloaded between passes). Pipeline runs 2-3 took 196-208 s: see the keep_alive section. | Kept as `reports/llm/bench_run3.json` for comparison |
| 4 | 2026-12-09 | The Week 9 gate-check run (`docs/checks/week09.txt`) with the final keep_alive settings. SCOUT, DETECTIVE and JUDGE come from the first attempt. That attempt was cut off before the pipeline step, and in it one SCRIBE call took 31,946 s (the laptop slept or Ollama stalled), so SCRIBE was measured again with `--resume`. During that second attempt Docker Desktop started by itself (process start 23:17 local, 3 minutes in): SCRIBE's median was 24.7 s and the pipeline took 118-133 s per incident. Those numbers are kept as `reports/llm/bench_run4_docker_started_midrun.json`, and SCRIBE and the pipeline were measured a third time with Docker stopped; the script now records Docker at every memory check (CRITIC point 2). Without Docker: SCRIBE 17.9 s, pipeline 91-104 s, so Docker explains most of the pipeline slow-down but only part of SCRIBE's. | **Yes: the table above** |

**Run-to-run variation.** The same script on the same laptop gave SCOUT medians of
about 6 s, 8.5 s and 7.2 s in runs 2, 3 and 4 (Docker stopped every time); between runs 3 and 4
the SCRIBE median went from 9.5 s to 17.9 s (1.9×) and JUDGE from 15.9 s to 20.1 s, while
DETECTIVE went the other way (39.9 s → 33.2 s). Differences of this size come from the laptop
(power state, background Windows work, what the disk cache still holds), not from the models;
Week 8 saw the same thing (1.5× between two identical 500k runs). So a single run is good for
"seconds or minutes?" questions and for the schema-valid rate, not for saying one model is
faster than another unless the gap is clearly larger than 2×.

## keep_alive decision (pipeline experiment)

`keep_alive` is how long Ollama keeps a model in RAM after a call. Keeping it saves the load
time (4-24 s) next time, but the four models need 2.6 + 6.7 + 3.1 + 3.7 ≈ 16 GB and the laptop
has 15.7 GB, of which only about 5-6.5 GB is free with Docker stopped. Run 3 showed DETECTIVE
taking 145-158 s in pipeline runs 2-3 instead of 46 s in run 1. To test the explanation
(paging), the pipeline was re-run 3 times with each setting, recording free RAM and the loaded
models before every step (`python scripts/llm_bench.py --pipeline-only LABEL [--keep-alive ...]`):

| Setting | Per incident (3 runs) | DETECTIVE call | Free RAM before DETECTIVE | Models loaded before DETECTIVE |
|---|---|---|---|---|
| old: scout 10m, detective 0, judge 5m, scribe 5m (`pipeline_configured.json`) | 104.5 / 123.7 / 274.4 s | 42.7 / 67.4 / 212.7 s | 0.67 / 0.61 / 1.11 GB | runs 2-3: scout + judge + scribe |
| **new: scout 10m, detective 0, judge 0, scribe 0** (`pipeline_judge_scribe_0.json`) | **86.2 / 92.2 / 94.9 s** | 33.2 / 37.5 / 38.1 s | 3.97 / 4.77 / 4.35 GB | scout only |

Reading: with three other models loaded, DETECTIVE (6.7 GB) did not fit, Windows paged, and its
call took up to 213 s. Unloading JUDGE and SCRIBE costs about 6-8 s of loading each per
incident, far less than the paging. **Decision (2026-12-09): judge and scribe keep_alive 0**
(`configs/models.yaml`); SCOUT stays loaded for 10 minutes because it runs on every incident and
is small. Only 3 runs per setting, but the effect (up to 5.6× on the DETECTIVE call) is far
larger than the run-to-run noise above.

## Per-incident time (the ATLAS question)

With the new setting one incident through all four roles took **86.2 / 92.2 / 94.9 s** in the
experiment and **104.0 / 103.3 / 91.4 s** in the gate run (run 4, Docker checked before every
step), including model loading. In run 4 only SCOUT was loaded before each step, so there was no
paging; the extra time is mostly DETECTIVE's load (12-28 s instead of 14-15 s) and slower
JUDGE/SCRIBE calls on the same day. With Docker Desktop running (the disturbed attempt) the same
pipeline took 118-133 s. So the honest range is **about 1.5-1.75 minutes per tiny incident**. That is with tiny prompts; with real bundles (SCOUT 8 s median) and a
DETECTIVE prompt of ~2,000-3,000 tokens (J4: about 27-49 s per 2,400 tokens for the 3B model,
slower for 8B), a realistic estimate is **2-4 minutes per incident**, inside the five-minute
guideline. The plan if it is exceeded: (1) DETECTIVE on qwen3:4b (already installed), (2) fewer
retries, (3) shorter DETECTIVE evidence. Measured for real in Week 12 (end-to-end runs).

## Rules and decisions

* Rejection rules (from the TESTER protocol): a role is replaced if it is below 90%
  schema-valid after at most 2 retries, or its p95 exceeds 120 s for one call. **No role was
  rejected**; the 16 GB model set (masterbook Part 4) is kept: SCOUT llama3.2:3b, DETECTIVE
  qwen3:8b, JUDGE gemma3:4b, SCRIBE phi4-mini.
* DETECTIVE runs with `think: false` (Qwen3's reasoning mode off for JSON roles, as in
  docs/HARDWARE.md and the Week 8 audit), so the measured times contain no hidden reasoning text.
* Largest bundle allowed: 40 lines / 1,500 tokens (docs/LLM_NOTES.md §4, J4).

## Known risk carried to Week 11

Ollama does **not** cancel a request when the client times out (run 2). A stalled call blocks
the model for every later request. `app/llm/client.py` retries on timeout, which can stack
work behind a stalled request; the orchestrator in Week 11-12 must unload the model
(`ollama stop`) after a timeout before retrying, as the benchmark does.

## What this benchmark can and cannot support

| Claim | Supported? |
|---|---|
| All four roles return schema-valid JSON on short log prompts (≥ ~89% with 95% confidence) | Yes |
| Order of magnitude of latency per call and per incident on this laptop | Yes (seconds to tens of seconds per call; about 1.5-1.75 minutes per tiny incident) |
| One model is faster than another by less than ~2× | No: run-to-run variation reached 1.9× (SCRIBE, runs 3 vs 4, both with Docker stopped) |
| Any model gives *correct* answers | **No**: this is a speed and format test. Correctness is measured on labelled data (SCOUT: docs/SCOUT.md; DETECTIVE/JUDGE in Weeks 11-13) |
| Behaviour on long prompts (1,500-token bundles, RAG context) | No: prompts here are 180-320 tokens; see LLM_NOTES.md §4 and SCOUT.md |
| Results with Docker running | No: measured with Docker stopped; SCOUT with the stack up is in SCOUT.md |

## TESTER review (J3) — triage

Raw output: `docs/agents/reviews/week09_j3_tester_bench.md` (qwen3:8b, verbatim).

| TESTER point | Decision |
|---|---|
| Cold start per role, one excluded warm-up call | **Accepted**, implemented |
| Seed 0 (`options.seed`, checked in the Ollama API docs) | **Accepted** |
| Log load / prompt-eval / eval durations and token counts from Ollama's counters | **Accepted** |
| Free RAM and page file before/after each role to detect swapping | **Accepted** (and extended to every pipeline step) |
| ≤ 2 retries, < 90% schema-valid or p95 > 120 s → reject | **Accepted** as the rejection rules |
| Its script outline | **Rejected**: `ollama run` has no `--temperature`, `--seed` or `--prompt` flags (checked with `ollama run --help`); `subprocess.run` has no `elapsed_seconds`; `statistics.quantiles(n=100)[99]` raises IndexError (it returns 99 values); its schema-valid figure counts the *failures*; its prompts contain no log text. The script uses Ollama's HTTP API instead. |
| Repetitions "once at temperature 0 and once at the role's temperature" | **Accepted**, plus unloading the model between the two passes, which the TESTER missed (the run-1 cache problem) |

## CRITIC review (J3) — triage

Raw output: `docs/agents/reviews/week09_j3_critic_bench.md` (qwen3:8b, verbatim; it reviewed the
run-4 table before the Docker re-measure). Verdict: APPROVE WITH CHANGES.

| CRITIC point | Decision |
|---|---|
| 1 Major: warm-up contamination ("the warm-up call is not excluded") | **Rejected**: its evidence is run 1, which this page already discards. The script excludes one warm-up call on a line that is not a benchmark prompt and unloads every model before each pass (`bench_role` in `scripts/llm_bench.py`) |
| 2 Major: background load is not controlled | **Accepted**, and it happened: Docker Desktop started itself during run 4. The script now records whether Docker Desktop is running at every memory check and names disturbed roles in the table header; the disturbed part was measured again |
| 3 Major: too few repetitions | **Partly accepted**: 30 prompts × 2 temperatures per role is the masterbook's size and enough for "seconds or minutes" and for the schema-valid interval; the pipeline has only 3 runs per setting, which is enough for the 5.6× keep_alive effect but not for small differences. Week 15 benchmarks use 5 runs per configuration (decision 2026-12-08) |
| 4 Minor: prompts are too easy | **Accepted as a stated limitation**: the times are lower bounds; real SCOUT bundles are measured in docs/SCOUT.md, DETECTIVE prompts in Week 11 |
| 5 Major: reliability claimed beyond the evidence | **Rejected**: the claim is limited to "short log prompts" with a 95% interval, and the table above lists long prompts and correctness as *not* supported |

Missed by the CRITIC: the 31,946 s SCRIBE call, and that SCOUT and JUDGE have role temperature 0,
so their two rows are two repetitions at the same temperature (useful as a repeatability check:
7.2 vs 7.1 s and 20.1 vs 19.9 s), not two temperatures.
