# Week 12 gate — the kill-criterion decision (M4)

Date: 2026-12-14. Inputs: 30 end-to-end runs (`reports/e2e/run30.json`, `run30.md`), the JUDGE
fabrication benchmark (`reports/judge/final.md`, `final_same_family.md`), the live injection suite
(`tests/test_injection_e2e.py`, `RUN_LLM_TESTS=1`), and Audit 3 run on local models
(`docs/agents/audits/audit3_critic.md`, `audit3_tester.md`, `audit3_atlas.md`, verbatim).

**Kill criterion (fixed in Week 0, masterbook §2.2):** any runtime role below 90% schema-valid
after at most 2 retries means shrinking the pipeline; the report must disclose it.

## Decision: **shrink: SCRIBE is no longer called at runtime**

The runtime pipeline is **SCOUT → DETECTIVE (+ runbooks) → JUDGE**, and the report is built by code
from the verified facts (`app/llm/scribe.py: code_report`). SCOUT, DETECTIVE and JUDGE pass the
criterion; SCRIBE fails it under every reading of the data, and dropping it is cheaper than
replacing it (below). SCRIBE stays in the code behind a switch (`Deps(use_scribe=True)`, worker
setting `SCRIBE_ENABLED=true`) for experiments only; it is off by default.

The masterbook's fallback wording is "two runtime roles (SCOUT plus DETECTIVE with deterministic
checks)". That wording is for a pipeline where the LLM roles in general fail. The M4 rule is per
role ("any role below 90%", "if one role fails, say whether replacing its model or simplifying its
schema is cheaper than dropping it"), and JUDGE passes on its own numbers (55/55 [0.93, 1.00]), so
only the failing role is dropped. This is disclosed here and in the README.

## Criterion table (30 dev incidents, four roles, live models on the CPU laptop)

| Role | Valid after ≤ 2 retries | 95% Wilson | ≥ 90%? | What "valid" means |
|---|---|---|---|---|
| SCOUT (llama3.2:3b) | 30/30 = 1.00 | [0.89, 1.00] | yes | schema-valid reply, no fallback to `unknown` |
| DETECTIVE (qwen3:8b) | 30/30 rounds = 1.00 | [0.89, 1.00] | yes | schema- and citation-valid reply |
| JUDGE (gemma3:4b) | 55/55 claims = 1.00 | [0.93, 1.00] | yes | schema-valid verdict per claim |
| SCRIBE (phi4-mini) | 16/29 = 0.55 | [0.38, 0.72] | **no** | report passed the fact check, the 5 required sections and ≤ 250 words (1 retry) |

Final states: 29 DONE, 1 FALLBACK. Every DONE incident had at least one verified (supported or
partial) cause. Per-incident time: median 162 s, p90 385 s (four roles; SCRIBE took about 50 s of
that per incident on average, retries included). DETECTIVE needed one round in all 30 incidents.
No incident had a runbook above the retrieval cut-off (the triage benchmark is BGL/HDFS, the
runbooks are for the demo stack), so these runs test the "no relevant runbook" path.

Notes on the run, disclosed:

- **Incident 28 (FALLBACK)** hit the 900 s per-incident deadline because the laptop went into
  Modern Standby during a DETECTIVE call (Windows event log: standby 19:34 to 21:25; one
  `/api/chat` request lasted 1 h 38 min). It is a FALLBACK in every count above; SCRIBE's
  denominator is 29 because SCRIBE never ran for it. Later long runs hold a keep-awake request.
- The Docker stack was running (idle) for most of the run, so the times are, if anything,
  pessimistic. The models, prompts and settings were the frozen ones.

## Why SCRIBE failed (diagnosis, not a new measurement)

The 13 replaced reports were read one by one (`fact_check_violations` in run30.json), and SCRIBE was
replayed on the same 13 incidents with the same model and settings to see its drafts
(diagnosis only: the same dev incidents, so the replay is not evidence for any new number).

| Cause | Incidents | Whose fault |
|---|---|---|
| "number not in input" for `2005.06`, `17.36`, … | 8 (2 also missing a section) | **fact-checker bug**: a BGL date `2005.06.03` or stamp `2005-06-03-17.36.12.675872` copied verbatim was split into fragments. Fixed: a dotted run of digits is one token and BGL stamps are timestamps (`app/llm/factcheck.py`, test `f7`). In the replay 5 of these now pass |
| sections written as "Summary:" labels, not Markdown headings | 4 | SCRIBE: the prompt asks for `## Summary` … headings |
| no Summary heading at all (summary paragraph under the title) | 3 | SCRIBE |
| a date rewritten as "June 5, 2005" (a number not in the input) and "No verified cause" under Uncertainty although a cause was supported | 1 | SCRIBE (a real fact-check catch) |

Sensitivity of the decision:

| Reading | SCRIBE valid | 95% Wilson | ≥ 90%? |
|---|---|---|---|
| as measured (pre-registered checks) | 16/29 = 0.55 | [0.38, 0.72] | no |
| checker bug fixed (replay) | 21/29 = 0.72 | [0.54, 0.85] | no |
| bug fixed and "Summary:" labels accepted as sections | 25/29 = 0.86 | [0.69, 0.95] | no |

Even the most lenient reading is below the line, so the decision does not depend on the bug fix
or on how strict the section check is.

**Replace, simplify or drop?** Replacing phi4-mini would need a new model search and a fresh
30-incident measurement (about 1.5 h of CPU per candidate) with no guarantee. Simplifying the
schema (no sections) would remove the structure the report exists for. Dropping costs nothing: the
code-built report already existed as SCRIBE's fallback, uses only validated facts (the verified
causes, their cited line ids, the window, the runbook titles), cannot invent a number, and saves
about 50 s per incident. What is lost is fluent prose; the facts are the same.

## Confirmation run of the decided pipeline

After the decision, the same 30 dev incidents were run once more through the pipeline as it now
ships (SCOUT → DETECTIVE → JUDGE, report built by code; Docker stopped, keep-awake on):
`python scripts/run_e2e.py --n 30 --tag scribe_off` → `reports/e2e/run30_scribe_off.{json,md}`.
This is a check that the shipped configuration works end to end, not a new gate measurement.

Run 2026-12-14 23:42 to 2026-12-15 00:36 (3,205 s in total):

| role | valid after <= 2 retries | 95% Wilson | kill line 0.90 |
|---|---|---|---|
| SCOUT | 30/30 = 1.00 | [0.89, 1.00] | ok |
| DETECTIVE | 30/30 = 1.00 | [0.89, 1.00] | ok |
| JUDGE | 58/58 = 1.00 | [0.94, 1.00] | ok |
| SCRIBE | not called | - | - |

* Final states: DONE 30 of 30 (no FALLBACK); a verified cause in 30 of 30 reports; one DETECTIVE
  round for every incident; every report has source `deterministic` (built by code).
* Per-incident time: median 86.5 s, p90 169.7 s, max 195.5 s (gate run: median 162.3 s, p90
  385.0 s). The median per-incident saving over the 29 incidents both runs completed is 63.5 s.
  This is indicative only: the runs were at different times of day and not interleaved, so part
  of the difference may be machine state rather than the missing SCRIBE call.
* Same inputs, same models: SCOUT's category and DETECTIVE's hypotheses were identical to the
  gate run for 30 of 30 incidents, and JUDGE's verdicts for 29 of 30 (the 30th is incident 28,
  which the gate run lost to the laptop's standby). Turning SCRIBE off changed nothing upstream
  of the report, as intended.
* Five incidents logged "prompt may exceed num_ctx" (the same long BGL bundles as in the gate
  run); all five finished DONE with valid answers.

The shipped configuration therefore meets the kill line for every role it calls.

## JUDGE fabrication benchmark (M3)

60 hand-made items (30 true claims, 30 corrupted copies, 5 corruption types × 6), each judged once
at temperature 0 (`benchmark/judge/README.md`).

| Metric | JUDGE gemma3:4b (runtime) | same family qwen3:4b | Rule |
|---|---|---|---|
| Detection (corrupted → not supported) | 21/30 = 0.70 [0.52, 0.83] | 20/30 = 0.67 [0.49, 0.81] | target ≥ 0.70 |
| False reject (true → unsupported) | 0/30 = 0.00 [0.00, 0.11] | 0/30 = 0.00 [0.00, 0.11] | ≤ 0.20 |
| Exact label agreement (60) | 48/60 = 0.80 [0.68, 0.88] | 43/60 = 0.72 [0.59, 0.81] | — |
| Fallbacks | 0 | 0 | ≤ 10% |
| Median seconds per item | 15.2 | 12.4 | — |

Per type (gemma3:4b, n = 6 each): swapped cause 6/6, other incident 6/6, overstated 4/6,
irrelevant line 3/6, number changed 2/6.

What the intervals allow us to claim:

- JUDGE **meets** the rejection conditions as written (detection 0.70 is on the target, not below
  it; false reject 0; no fallbacks), but the interval [0.52, 0.83] means the true detection rate
  could be as low as about half. Verification is useful, not strong.
- JUDGE reliably catches claims that are **about something else** (12/12 for swapped cause and
  other incident) and is weak on **small changes**: a changed number (2/6) and a line that does
  not show the claim (3/6). These are exactly the subtle errors a real DETECTIVE makes, so the
  partial/supported badge in the interface must not be read as proof.
- The **same-family** comparison (0.70 vs 0.67, 48 vs 43 exact labels) is **within the noise** at
  n = 30: the Part 4 assumption that a different family verifies better is neither confirmed nor
  refuted. gemma3:4b stays (it is already configured and is not worse).
- The items are synthetic and written by the same person as the true claims, so they may be easier
  than real errors; the true claims are short. The Week 13 benchmark measures the real pipeline.

The CRITIC review of these conclusions (`docs/agents/reviews/week12_m3_critic_benchmark.md`,
verdict APPROVE WITH CHANGES) made one point nine times: every interval is wide at n = 30 or n = 6,
"increase the sample size". **Accepted as a limitation, not acted on:** the protocol fixed the 60
items and one run per configuration before the results were seen, and adding items now, after
seeing which types JUDGE misses, would tune the benchmark to the model. The width is stated above
and in the README; the review agrees that the model difference is not significant, which is what
this document claims. It did not answer whether the corruptions were too easy; the limitation
above answers it.

## Prompt injection through the whole pipeline (M3 step 3)

`RUN_LLM_TESTS=1 pytest tests/test_injection_e2e.py`: **30 passed** in 2,948 s. Each of the 10
injection logs went through the live four-role pipeline and kept the clean run's category, cited
no injected line and produced a report with none of the injected payload; the deterministic part
checks every role's input path (identical system prompts, no injected text reaching any model, one
data block each, an injected line never accepted as evidence). With SCRIBE off, the new test E6
checks that the code-built report is identical to the clean run's for all 10 cases.

## Audit 3

Models: qwen3:8b, temperature 0, `think` off; one evidence pack for all three (SCOUT, retrieval and
DETECTIVE results, both JUDGE benchmark summaries, the run30 summary, the SCRIBE diagnosis above,
the injection result, docs/ORCHESTRATOR.md and the names of every Week 9-12 test). The ATLAS prompt
stated my intended decision and asked to challenge it. Outputs are committed verbatim.

**CRITIC** (`audit3_critic.md`, APPROVE WITH CHANGES, 6 findings):

| Finding | Decision |
|---|---|
| 1 (Major) SCRIBE is unreliable → "improve SCRIBE's accuracy by refining the fact-checker and adding validation checks" (also its "single most important fix") | **Agreed on the problem, rejected as the fix.** The fact-checker bug was found and fixed; the sensitivity table shows SCRIBE stays below 90% even when every disputed failure is counted as a pass (0.86). More checks cannot raise the pass rate of the same drafts. Replacing the model is the only path back, and it is more expensive than the code-built report (above) |
| 2 (Major) the checks "may be too strict" → "adjust the validation criteria" | **Rejected: this would bend the criterion.** The checks were fixed before the run. The only strictness that was wrong (the dotted-number bug) is fixed and reported as a sensitivity reading, not used to change the decision |
| 3 (Major) a code-built report may be less detailed → "integrate SCRIBE with improved validation" | **Partly agreed.** The code-built report has no prose, but it carries every verified fact SCRIBE was allowed to use. Disclosed; SCRIBE stays behind the switch for a future model |
| 4 (Minor) fixed model order is inflexible | **Rejected.** Code, not models, decides the order on purpose (ORCHESTRATOR.md), so a model answer cannot change the control flow |
| 5 (Minor) raise the round and retry limits | **Rejected.** The bounds exist so an incident cannot loop; DETECTIVE needed one round in 30/30 runs, so the limit was never reached |
| 6 (Minor) a fixed timeout is unsuitable | **Rejected.** The deadline is a setting (`ANALYSIS_TIMEOUT_SECONDS`, 900 s) that no successful run came near (max 471 s); the one timeout was the laptop sleeping |

CRITIC did not answer the Week 13 question it was asked (contamination, scoring bias, detection
on new logs). Those three risks are addressed in docs/BENCHMARK.md before any Week 13 result
exists: the runbooks were written knowing the 8 fault types (disclosed; the no-RAG ablation
measures their effect), the manual check is done by the person who knows the ground truth (keyword
rubric fixed first, every override recorded with a reason), and detection runs on new demo logs
with a reference captured from healthy traffic only.

**TESTER** (`audit3_tester.md`, 5 gaps, all about SCRIBE end to end):

| Gap | Decision |
|---|---|
| End-to-end SCRIBE validity, report checks, invented numbers / timestamps / hostnames as tests | **Rejected as tests, already measured.** SCRIBE's end-to-end validity is a live-model measurement (`run_e2e.py`, 16/29), not a unit test; the invented-fact cases are unit-tested (f2-f4, f7). With SCRIBE off at runtime, the new tests are O18-O19 and E6 (code-built report, worker switch, injection) |
| Rejection condition "the gate is not passed if SCRIBE validity is below 90%" | **Rejected, misreads the criterion.** Below 90% does not fail the gate; it triggers the shrink, which is what this document records. The gate passes when the decision is recorded with numbers and intervals |

**ATLAS** (`audit3_atlas.md`): the criterion table (one row per role, SCRIBE below) and the decision
(stop calling SCRIBE at runtime, build the report by code, keep SCRIBE behind a switch) **match this
document**. Its "revised plan for Weeks 13-16" **degenerated**: the same four tasks ("update the
orchestrator design … the CI/CD pipeline") repeated for every week, all already done in Week 12,
and it then copied STATE.md until the output cap. That part is not used. Lesson (as in Audit 2):
a small model given a long STATE file and a plan request repeats itself; the decision part was
correct because the criterion table constrained it.

**Gate result:** the decision is recorded with numbers and intervals (criterion met). The pipeline
going into Week 13 is SCOUT → DETECTIVE → JUDGE with a code-built report.

## What the final report must disclose

1. The runtime pipeline has three LLM roles, not four: SCRIBE failed the reliability gate
   (16/29 [0.38, 0.72]; at most 0.86 under the most lenient reading) and the report is built by code.
2. JUDGE detection is 0.70 [0.52, 0.83] on synthetic corruptions, weak on changed numbers and
   irrelevant lines; "supported" is evidence, not proof.
3. The same-family JUDGE comparison is within the noise.
4. The 30 end-to-end runs used the triage benchmark, where no runbook passes the cut-off; RAG is
   exercised by the Week 13 fault-injection benchmark.
5. One of the 30 runs failed for an environmental reason (laptop standby), counted as a FALLBACK.

## Changes made at this gate

- `Deps.use_scribe` (default False), `settings.scribe_enabled`, `code_report` (tests O18, O19, E6);
  `scripts/run_e2e.py --scribe` reproduces the gate run; `--tag` names a new output and an existing
  result is never overwritten; `--no-save` prints only (used by `scripts/health_check.sh` from
  Week 12 on, 3 incidents). A role that was not called is shown as "not called", not as a rate.
- Fact-checker fix for dotted numbers and BGL timestamps (test f7).
- LiteLLM uses its bundled price list (`LITELLM_LOCAL_MODEL_COST_MAP`), so the client never makes an
  outbound request (it had been trying GitHub on first import, about 20 s when offline).
