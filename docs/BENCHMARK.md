# Fault-injection benchmark (Week 13, N0–N3)

The project's main evidence: break a small demo system in eight known ways and check whether
LogSentinel names the right root cause. Everything below the "Protocol" heading was written
**before** the test incidents were analysed.

## 1. The demo system (N0)

`demo/docker-compose.yml` (Compose project `lsdemo`), all images pinned, all ports on 127.0.0.1:

| Service | What it is |
|---|---|
| `app` | FastAPI "shop" (`demo/app/shop.py`), uvicorn with 2 workers, 512 MB memory limit, 1 CPU; logs `YYYY-MM-DD HH:MM:SS.mmm LEVEL component: message`, one file per process (`app.<pid>.log`) |
| `pg` | PostgreSQL 17 (alpine), data on a 160 MB tmpfs, 2,000 seeded items |
| `dbproxy` | toxiproxy 2.12.0 between the shop and PostgreSQL (used to add latency) |
| `redis` | cache |
| `pricing` | a small HTTP stub the shop calls for prices |
| `loadgen` | open-model load: 20 requests/s, mix 45% list / 15% create / 25% cache / 15% price |

The shop's SQLAlchemy pool is small on purpose (5 + 5 overflow, 3 s pool timeout, 5 s statement
timeout). Every 15 s it logs container memory, CPU throttling and pool usage (`shop.stats`), with a
WARNING when memory passes 90% of the limit or the CPU quota throttled at least half of the
scheduler periods. The runner also records the shop container's Docker events (`oom`, `die` with
the exit code, `start`) as `docker.events` lines, as a log collector on a container platform
would, and merges everything by timestamp into one `app.log` per run (`benchmark/run_all.py`).
`demo/shipper.py` ships the log file to LogSentinel's `/v1/ingest` in batches with idempotency
keys (resumable with an offset file).

## 2. The eight faults (N1)

`demo/faults.py`; each fault has a category, a one-sentence expected cause and a keyword rubric
(all written before the first run).

| Fault | How it is injected | Category | Rubric (every group must match, any word of a group) |
|---|---|---|---|
| db_down | `docker compose stop pg` | dependency_failure | (database, postgres, db) AND (stop, down, unavailable, shut, not running, terminat, closed, refus, crash) |
| cpu_stress | 4 CPU-burning processes inside the app container | resource_exhaustion | (cpu, processor, compute, throttl) |
| oom | `docker update --memory 150m` on the app | resource_exhaustion | (memory, oom, out of memory) |
| net_delay | toxiproxy latency 400 ± 50 ms on the DB path (server → shop) | network | (latency, delay, slow network, network, round trip) |
| disk_full | fill PostgreSQL's tmpfs with a file | storage | (disk, space, full, storage, filesystem, enospc) |
| bad_config | recreate the app with `SHOP_DB_HOST=pg-primary` (does not exist) | configuration | (config, setting, host, hostname, pg-primary, environment, dns, resolve) |
| dep_5xx | the pricing stub returns HTTP 503 | dependency_failure | (pricing) AND (503, 5xx, unavailable, error, fail) |
| pool_exhaust | a transaction holds `LOCK TABLE items IN ACCESS EXCLUSIVE MODE` | resource_exhaustion | (pool) AND (exhaust, limit, lock, block, slow, timeout, timed out, wait, ran out, saturat, starv) |

Each injector has a cleanup, and the runner checks that the shop is healthy again before the next
unit. Ground truth: `start` is taken just before the injecting command (the first OOM kill came
6 ms after `docker update`), `end` just before cleanup. `tests/test_faults_rubric.py` checks that there are 8 faults with taxonomy categories, that each
expected-cause sentence satisfies its own rubric, and that typical vague or wrong causes are
rejected (e.g. "database connections timed out" is not pool exhaustion: it must name the pool).

### N1 hand test: every injector once by hand, before any benchmark run

`python handtest.py` (reset, 60 s normal traffic, fault held 60 s, cleanup, 120 s recovery; the
logs were read per phase). Raw logs stay outside git (`data/demo/handtest*`). The first pass found
four problems, all fixed **before any benchmark data existed**:

| Finding (first pass) | Evidence | Fix |
|---|---|---|
| Damaged log lines | 2–183 lines per 6,000 had two records fused (`...overf2026-12-14 ... WARNING`): the shop's processes appended to ONE file on a Docker Desktop bind mount, where appends from different processes are not atomic and overwrite each other | one file per process (`app.<pid>.log`), merged by timestamp at the end of each unit (`run_all.merge_logs`, unit-tested) |
| cpu_stress invisible | no WARN/ERROR line at all; volume fell only to ~65% (the detector needs < 50%); `cpu_throttled_pct=100` appeared only inside INFO stats lines | a WARNING when ≥ 50% of CPU periods are throttled, the same rule the shop already had for memory |
| oom impossible from the app log | the killed processes cannot log their own death; only 8 restarts with no reason were visible | the container's Docker events are recorded as log lines (`docker.events: container ... event=oom`, `event=die exitCode=137`) |
| net_delay looked exactly like db_down | identical WARN/ERROR template sets (incl. `connection timeout expired`): with 1,000 ms per server message a Postgres connect (≈ 4 messages) exceeded the 3 s connect timeout, so "delay" behaved like "database unreachable" | latency 400 ± 50 ms: connections still succeed, round trips are slow |

Two smaller fixes: Docker's output is decoded as UTF-8 (the Windows default code page crashed a
reader thread), and the event recorder writes to a file (a pipe filled after 3 events and lost the
rest; found by re-running oom with an unfiltered `docker events` next to it).

Second pass (all 8 faults, the fixes in place) — WARN/ERROR lines while the fault was active,
most frequent templates:

| Fault | Distinguishing lines in the shop's log | Shared symptoms |
|---|---|---|
| db_down | `OperationalError: connection timeout expired` (the proxy accepts, the server is gone) | slow requests, pool timeouts |
| cpu_stress | `container CPU throttled in N% of periods` (8 in 60 s) | a few slow requests (67 WARN) |
| oom | `docker.events ... event=oom` (10 in 60 s), worker deaths `Child process [N] died`, then a crash loop: `event=die exitCode=137` + `event=start` (8 each) | almost no traffic (60 lines in 60 s) |
| net_delay | only slow requests (902) and some pool timeouts (140); no connection errors | slow requests, pool timeouts |
| disk_full | `could not extend file ...: No space left on device` (150) | — |
| bad_config | `[Errno -2] Name or service not known` (230); `event=die exitCode=0` + `event=start` (the re-deploy) | slow requests, pool timeouts |
| dep_5xx | `pricing service returned 503 for item N` (198) | — |
| pool_exhaust | `canceling statement due to statement timeout` (130) | slow requests, pool timeouts (359) |

Every fault shows its effect, every cleanup restored health within 1–13 s, and every recovery
window was clean (db_down: a few pool timeouts for ~10 s while connections were re-opened;
bad_config: the cleanup re-deploy had to kill the broken container, `event=die exitCode=137`, after
the fault window). oom and bad_config were re-run once more after the event-recorder fix. Four
faults share "slow requests + pool timeouts"; only one or two specific lines separate them
(db_down, net_delay, bad_config, pool_exhaust), and net_delay has none of its own: it can only be
told apart by the *absence* of connection errors and statement timeouts. Expected: net_delay is the
hardest fault; dep_5xx and disk_full the easiest (one explicit line each).

### N1 CRITIC validity review (local qwen3:8b, `docs/agents/reviews/week13_n1_critic_validity.md`)

Verdict "approve with changes"; every finding checked against the hand-test logs:

| Finding | Severity | Decision |
|---|---|---|
| net_delay has the same symptoms as db_down and no line of its own | Major | Half right. It differs from db_down (no `connection timeout expired`; 140 vs 990 ERROR lines), but it has no line of its own. The suggested fix ("log 'network latency detected'") would make the shop name the answer, which no real service does and which the same review prompt counts as "trivially revealing". **Documented, not changed**: net_delay is the hard case and is reported per fault. |
| bad_config has only one explicit line; add "DNS resolution failed / host not found" | Major | Rejected: that line already exists (`[Errno -2] Name or service not known`, 241 lines), plus the re-deploy's `event=die exitCode=0` / `event=start`. |
| pool_exhaust: add "statement timeout" lines | Major | Rejected: already there (`canceling statement due to statement timeout`, 130 lines). |
| cpu_stress: add "CPU usage exceeded 90%" | Minor | Same as the throttling warning added after the first pass; no change. |
| oom depends on Docker events, which not every environment collects | Minor | Accepted as a documented limit: without container events, the app log alone shows only restarts with no reason (first pass). Results for oom assume a collector that records them. |

My own addition: three faults have one explicit, standard message that points at the cause
(disk_full: ENOSPC, dep_5xx: `pricing service returned 503`, oom: `event=oom`). These are the real
messages of these failures, so they stay; they are expected to be the easy cases, and the per-fault
table will show it.

## 3. Protocol (N2), fixed before analysing any test incident

**Runs.** `benchmark/run_all.py --faults all --runs 5`. For every run the order of the 8 faults is
shuffled. Each unit:

1. reset the stack (`down`, then `up -d --build`), wait until healthy;
2. 5 minutes of normal traffic plus a random 0–60 s offset;
3. inject, hold 180 s, clean up, 60 s recovery;
4. stop the load generator and the app; save `app.log` and `gt.json` (fault, category,
   expected cause, start and end times).

A 60-minute healthy capture (`run_all.py --healthy 3600`) comes first. Checksums of every file are
in `data/benchmark/SHA256SUMS` (raw data stays out of git, like the public datasets).

**Split** (`benchmark/SPLIT.md`, written before the first run): runs 1–2 = dev (16), runs 3–5 =
test (24). Nothing is tuned after looking at a test incident; anything changed after that is
labelled post-hoc.

**Detection** (`benchmark/detect.py`, deterministic). The public-dataset detectors of Weeks 5–8 are
trained on HDFS sessions and do not apply to this shop's logs, so the demo uses a simple window
detector (`app/ml/window_detector.py`) fitted on the first 30 healthy minutes only. A 30 s window is
flagged when it has a template never seen in healthy data, more WARN/ERROR lines than the healthy
maximum, or less than half the healthy median volume. Flagged windows within 2 minutes form one
incident (the Week 10 grouping) and the Week 10 builder makes the bundle. A fault counts as
detected when an incident has a flagged window between fault start and fault end + 60 s.

**Analysis.** `benchmark/score.py` runs the Week 12 orchestrator with the models and prompts as
committed at the end of Week 12 (no change for the benchmark). Docker is stopped during the LLM
runs, the model outputs are stored per incident, and every table is rebuilt from the stored
outputs by `python benchmark/score.py --report`.

**What is scored.**

| Metric | Definition |
|---|---|
| category accuracy | SCOUT's category equals the fault's category |
| top-1 | the first hypothesis a user would see matches the fault |
| top-3 | any of the (at most 3) hypotheses a user would see matches |
| time per incident | wall time of the orchestrator per incident, from its first state to DONE/FALLBACK (`OrchestratorOutput.seconds`; median, p90), Docker stopped |
| time to detection | end of the earliest flagged 30 s window of the matched incident that ends after the fault start, minus the fault start |
| false-positive rate | flagged 30 s windows ÷ hours of healthy data never used for fitting (windows × 30 s), reported per window and per hour, separately for: the second healthy half-hour (minus its two partial boundary windows), and the normal prefix of every run (complete windows ending before the fault start, minus the first window after the reset) |

"Would see" = the hypotheses JUDGE kept (supported or partial), in DETECTIVE's rank order. An
undetected fault, a FALLBACK or "no verified cause" is a miss: the denominator is always all
incidents of the split (24 on test). Intervals: 95% Wilson.

**Match = rubric + manual check.** The keyword rubric is applied automatically. Then every
presented hypothesis is checked by hand and recorded in `benchmark/manual_check.csv`:

| Column | Meaning |
|---|---|
| split, config, unit, fault_id | which incident and which configuration |
| rank | 1–3, position the user would see |
| cause | the hypothesis text, verbatim |
| rubric | yes/no from the keyword rubric |
| manual | yes/no from the reviewer: does the sentence name the injected cause (not only a symptom)? |
| note | reason whenever manual ≠ rubric |

The manual decision wins where it is filled in; the number of overrides is reported. Known bias:
the reviewer (Claude, as the owner delegated the benchmark) knew the ground truth while checking.
The rubric is reported next to the final numbers so both can be compared.

Manual rule: a hypothesis matches when it names the injected mechanism or its direct effect at the
component level (e.g. "database server unavailable / connections refused" for db_down), not when it
only restates a symptom that several faults share (e.g. "requests are slow"). Correct component but
wrong mechanism (e.g. "database disk full" for db_down) is no match.

**Configuration under test** (frozen before any benchmark incident was analysed): the Week 12
gate pipeline, SCOUT (llama3.2:3b) → retrieval (hybrid, cut-off 0.4328, k 3) → DETECTIVE (qwen3:8b)
→ JUDGE (gemma3:4b), report built by code (SCRIBE off, docs/GATE_W12.md). Scoring reads the
hypotheses, so the report writer does not affect top-1/top-3.

**Known contamination:** the runbook corpus (Week 11) was written knowing the eight fault types of
this benchmark, so retrieval has an advantage it would not have on unknown faults. Ablation (b)
measures how much the pipeline depends on it; the runbooks were frozen before any benchmark log
existed and are not edited afterwards.

**TESTER protocol review** (local qwen3:8b, `docs/agents/reviews/week13_n2_tester_protocol.md`).
It mostly restated this section. Triage: its rubric template lists faults this benchmark does not
have (cpu_overload, memory_leak, network_down, app_crash, auth_failure) → rejected, the rubric is
the one in `demo/faults.py`; its CSV description calls `unit` a fault name and `fault_id` an
incident id → wrong (`unit` = `db_down-r3`, `fault_id` = `db_down`), the table above stands;
"would see" undefined and reviewer bias unmentioned → both already defined above; how the
false-positive rate, time to detection and time per incident are computed → **accepted**, the
metric table now gives the exact computation (taken from `benchmark/detect.py` and the
orchestrator, not changed).

**Ablations (N3)** on the same 24 test incidents: (a) full; (b) no runbook retrieval (a second real
run); (c) no JUDGE filtering = DETECTIVE's first answer from run (a); (d) SCOUT only = category
accuracy from run (a). L4 (similar past incidents) is measured on the 16 dev incidents: full vs
full + memory, where the memory holds every *other* dev incident with its expected cause as the
"confirmed" cause (an optimistic set-up: the same fault from the other dev run is usually in memory).

**Rejection conditions** (the result is reported but not claimed as evidence if any holds):

1. fewer than 20 of the 24 test faults detected (then the root-cause numbers mostly measure
   detection);
2. a prompt, model, rubric or detector rule changed after a test incident was seen (post-hoc);
3. more than 10% of test incidents end in FALLBACK for reasons outside the pipeline (Docker or
   Ollama restarted, laptop sleep);
4. any fault whose injector did not show its effect in the logs (checked in `gt.json` + logs);
   such a unit is re-run with a new run number, never edited.

Differences between configurations smaller than about 4 incidents of 24 are inside the noise
(overlapping Wilson intervals); the report says so instead of ranking them.

## 4. Collection and detection results (N2)

**Healthy reference.** 60 minutes (2026-12-14 21:33–22:33 UTC), 72,804 lines, all INFO: not one
WARNING or ERROR, no container events.

**Fault runs.** 40 units (8 faults × 5 runs), 16 dev and 24 test as in `benchmark/SPLIT.md`.
Checksums of every file: `data/benchmark/SHA256SUMS` (82 files). After every cleanup the shop was
healthy again within 0.4–15.3 s.

**Every injector showed its effect** (rejection condition 4). WARNING + ERROR lines in the
normal prefix → during the 180 s fault, per run:

| Fault | before → during (5 runs) | other evidence |
|---|---|---|
| bad_config | 0 → 5,490–5,873 | 4 container events per run (app recreated) |
| cpu_stress | 0 → 24–73 | CPU throttling and slow-request warnings |
| db_down | 0–1 → 5,060–5,727 | |
| dep_5xx | 0 → 521–584 | |
| disk_full | 0 → 522–564 | ENOSPC errors |
| net_delay | 0 → 3,004–3,249 | |
| oom | 0–2 → 22–33 | 35–45 `event=oom` container events per run |
| pool_exhaust | 0 → 4,236–4,486 | |

The few "before" lines (db_down-r1, oom-r2, oom-r3) are 0.007–0.204 s before the recorded
injection time: the fault already acts while the runner is still writing the timestamp. That is a
timestamp artefact, not a warning in healthy traffic.

**Interruption, disclosed.** The collection stopped on 2026-12-15 at 07:54 IST during
`bad_config-r3` (the laptop session ended). It resumed on 2026-12-21; `run_all.py` skips units
that already have `gt.json`, so the unfinished unit was collected again from the start and no unit
was edited. During the resumed part the (idle) LogSentinel stack was found running from 19:13 to
19:36 IST, i.e. during `bad_config-r3`, `disk_full-r3` and the reset of `oom-r4`; measured idle use
was about 3% of one core and about 200 MB RAM, and it was stopped. Those units look like the
others (same effect sizes, detection times inside the range of the other runs).

**Shipping through LogSentinel (N0).** The healthy log was sent once to the running LogSentinel
stack with `demo/shipper.py --once` (source `w13-healthy`): 72,804 lines in 146 batches in 11 s.
The offset file was then deleted and the same file shipped again; the database still held 146
batches and 72,804 events (idempotency keys), and `scripts/verify_counts.py --source w13-healthy`
passed (every batch processed, stored = accepted, no duplicate keys, every event templated).
LogSentinel's served HDFS models score block-id sessions, which this log does not have, so the
false-positive rate below comes from the window detector, the detector the demo uses.

**Detection** (`python benchmark/detect.py`, `reports/benchmark/detection.{json,md}`):

| Measure | Result |
|---|---|
| faults detected | **40/40** (dev 16/16, test 24/24) |
| false positives, second healthy half-hour (never used for fitting) | **0 of 60** windows = 0 per hour |
| false positives, normal prefix of every run | **0 of 404** windows = 0 per hour |
| time to detection, all runs | median 17.7 s, range 1.0–37.4 s (dev median 16.1, test median 21.2) |

With 0 of 464 healthy windows flagged, the 95% Wilson interval for the false-positive rate per
window is [0, 0.82%]; it is measured on 3.9 hours (464 × 30 s) of this one shop's traffic only and
says nothing about other applications.

**Extra incidents per run (1–3).** Besides the fault itself, the detector also flags two capture
boundaries, both left out of the false-positive rate by the protocol above: the partial first
window after a stack reset (23 runs, reason `volume`: the shop has just started) and the window in
which the runner stops the shop at the end of the unit (25 runs, reasons `novel` + `volume`: the
uvicorn shutdown messages `Received SIGTERM`, `Shutting down` were never in healthy traffic). In a
real deployment the first is a true event (a restart) and the second would not exist. When the
shutdown window lies within 2 minutes of the fault's last flagged window it joins the fault's
incident, so some bundles also contain shutdown lines; the error analysis checks whether that
misled the analysis.

## 5. End-to-end results and ablations (N3)

The test split was run **once** with the frozen configuration (21–22 Dec 2026, Docker stopped,
CPU only), after the dev runs; no prompt, model, rubric or detector rule was changed after a test
incident was seen. All tables are rebuilt from the stored outputs by
`python benchmark/score.py --report` (`reports/benchmark/results.{md,json}`); the manual decisions
are in `benchmark/manual_check.csv` (342 presented hypotheses, every one checked).

| split / configuration | n | top-1 | top-3 | category | median s | p90 s |
|---|---|---|---|---|---|---|
| dev / full | 16 | 8/16 = 0.50 [0.28, 0.72] | 12/16 = 0.75 [0.51, 0.90] | 2/16 = 0.12 [0.04, 0.36] | 122 | 136 |
| dev / full + memory | 16 | 10/16 = 0.62 [0.39, 0.81] | 12/16 = 0.75 [0.51, 0.90] | 2/16 | 173 | 208 |
| **test / full** | **24** | **9/24 = 0.38 [0.21, 0.57]** | **16/24 = 0.67 [0.47, 0.82]** | **5/24 = 0.21 [0.09, 0.41]** | **146** | **178** |
| test / no runbook retrieval | 24 | 13/24 = 0.54 [0.35, 0.72] | 15/24 = 0.62 [0.43, 0.79] | 5/24 | 143 | 173 |
| test / no JUDGE filtering | 24 | 9/24 (identical to full) | 16/24 (identical) | 5/24 | — | — |
| test / SCOUT only | 24 | — | — | 5/24 = 0.21 [0.09, 0.41] | — | — |

Brackets: 95% Wilson intervals. All 40 faults were detected and all 80 pipeline runs (16 + 16
dev, 24 + 24 test) ended DONE (no FALLBACK), so every miss above is a wrong or missing cause, not
a crash.

**Rubric vs manual.** The keyword rubric alone gave test/full 11/24 top-1 and 18/24 top-3; the
manual check lowered that to 9 and 16. Overrides on test: full 8, no-retrieval 7, no-JUDGE 8
(dev: 6, 5, 7), each with a written reason in the CSV. Most were a hypothesis that names the
right component but the wrong mechanism ("the pool is too small for the load" for a table lock)
or that explains the runner's shutdown rather than the fault. Two went the other way ("the data
volume reached its capacity" for disk_full has no rubric keyword).

**What the numbers support, and what they do not.**

- On this shop, the full pipeline names the injected cause first in about 4 of 10 held-out
  incidents and within its top 3 in about 2 of 3 — with intervals wide enough (0.21–0.57 and
  0.47–0.82) that "between a fifth and a half" and "between half and four fifths" are the honest
  readings.
- **Retrieval did not help here.** Without runbooks top-1 was 13/24 vs 9/24, top-3 15/24 vs
  16/24. Paired, the top-1 difference rests on 4 incidents that only the no-retrieval run got
  right and none the other way (exact McNemar p = 0.125). That is inside the noise at n = 24, so
  the result is "no measurable benefit from retrieval on this benchmark", **not** "retrieval
  hurts". The error analysis (`docs/ERROR_ANALYSIS.md`) shows the mechanism behind the trend:
  the generic connection-pool runbook outranks the specific one whenever the pool time-out line
  is in the bundle.
- **JUDGE changed nothing measurable**: identical top-1/top-3 with and without it on all 40
  incidents. JUDGE marked every wrong first hypothesis "supported", because the cited log line
  does support the symptom it states.
- **Memory of past incidents** (dev only, optimistic set-up): +2 top-1 (8 → 10), both dep_5xx,
  p = 0.5 — not evidence of a benefit.
- **SCOUT's category** is right in 5/24 (test) and 2/16 (dev); it labels most incidents
  `application_error`. The category column of the incident list should not be trusted on this
  kind of application.
- Time per incident is 2–3 minutes on this laptop's CPU (median 146 s, p90 178 s on test); that
  is a property of the hardware and models, not a target.

**Rejection conditions (§3):** 24/24 test faults detected (condition 1 not met); no change after
seeing test incidents (2 not met — the only later code change is the rounding of the time to
detection in the report text); 0 FALLBACK (3 not met); every injector's effect checked (§4, 4 not
met). The result therefore stands as evidence, within the limits below.

**Limits.**

1. **One application, eight faults, 24 test incidents.** The intervals are wide and the results
   say nothing about other systems or fault types.
2. **Reviewer bias.** The manual check was done by the AI assistant that also built the
   pipeline, knowing the ground truth; the rule, the per-row reasons and the rubric numbers are
   published so the owner can re-check every decision.
3. **Runbook contamination.** The runbooks were written knowing the eight fault types; retrieval
   still did not help, but on unknown faults it would have even less to offer.
4. **Benchmark-harness artefact.** In 4 of the 15 test misses (cpu_stress-r3/r4/r5,
   dep_5xx-r4), the runner's shutdown of the shop joined the fault's incident, and the model
   explained the shutdown instead of the fault. In a real deployment that shutdown would not
   exist. The numbers above still count these as misses.
5. **Memory set-up** is optimistic (the other dev run of the same fault is in memory) and only
   measured on dev.
6. **The "pool exhausted" rule.** For pool_exhaust, the bare statement "the connection pool is
   exhausted" was accepted as the direct component-level effect (as the rubric written before the
   runs does). The same sentence is DETECTIVE's first answer for most database faults, so part of
   the pool_exhaust accuracy is a default guess that happens to fit.

The single run that would most reduce uncertainty is a fresh collection of new incidents (more
runs per fault, with the harness fix of `docs/ERROR_ANALYSIS.md` §5) scored with and without
retrieval — the one comparison whose direction is unclear.

**CRITIC result-interpretation review** (local qwen3:8b,
`docs/agents/reviews/week13_n3_critic_results.md`, verdict APPROVE WITH CHANGES). Triage: runbook
contamination, the size of the benchmark and SCOUT's categories → already limits 1, 3 and the
category bullet, no change; "use rubric and manual check together" → that is the protocol,
rejected; reviewer bias (its "single most important thing") → **accepted in part**. An
independent human re-check is an owner action (the CSV is laid out for it). What can be measured
now: manual and rubric agree on 301 of 342 presented hypotheses (Cohen's κ = 0.76; test κ = 0.76,
dev κ = 0.74), and 36 of the 41 disagreements made the result *stricter* (rubric yes → manual
no). The manual check lowered the headline numbers rather than raising them, which argues against
a favourable bias but does not rule out bias in individual decisions.
