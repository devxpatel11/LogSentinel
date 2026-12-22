# Retrospective (Week 16, Q4)

> **Disclosure (Appendix C.1).** Q4's retrospective is an L0 task in the masterbook (MENTOR may
> only ask questions). The owner delegated it, so this draft was written by the AI assistant
> (Claude Code) from the project record: docs/STATE.md (decisions, audits, risks), the weekly
> checks in docs/checks/ and the reports they cite. Every lesson below points to a measured event,
> not to an opinion. The parts only the owner can answer (what *surprised them*, what they still
> cannot explain without notes) are left as questions at the end; the MENTOR session that would
> test this draft is an owner item.

One specific lesson per learning area, each with the example that taught it and what to do
differently next time.

## 1. Backend

**Lesson: measure the shape of the load before tuning the code; the slow part was not where it
looked.**

Example. Under 20 concurrent clients (Week 15, P0) ingest p95 was 660 ms, three times the
200 ms target. Stopping the worker did not help (p95 608 ms), so the worker's writes were not the
cause. One request alone took about 45 ms; five arriving together took about 490 ms each. The
server's own access log and `pg_stat_activity` (Postgres mostly in `ClientRead`, waiting for the API)
put the delay inside the API: a single uvicorn process made concurrent batches take turns on one
interpreter lock, and SQLAlchemy sent each 500-line batch as 500 single-row statements. The fixes
were four processes, a cheaper redaction step (17.5 → 9.7 ms per batch, identical output), and one
`INSERT ... SELECT FROM unnest(...)` per batch. Result: 2,508 lines/s at p95 148–190 ms over
7 runs. The same bulk-insert pattern in live detection removed the 65,535 bind-parameter limit
that had silently stalled detection in the chaos runs.

Next time: begin with the cheap experiments that split the cause (one request vs several at once,
worker on vs off, what the database is waiting for) before changing code (docs/PERFORMANCE.md,
"Profiling: what was slow").

## 2. LLM fundamentals

**Lesson: a local model fails silently, not loudly; the context window and repetition are
the two that hurt.**

Example. In the J4 needle test the fact was found 60/60 times up to 9,536 tokens, but when a
prompt exceeded `num_ctx` Ollama dropped the *start* of the prompt without an error, which
removes the system instructions first. A second example: gemma3:4b at temperature 0 looped until
"token repeat limit reached"; it needed temperature 0.2, a fixed seed and repeat_penalty 1.15.
Both led to the context guard in `app/llm/client.py` (refuse a prompt that cannot fit) and the
40-line / 1,500-token cap on evidence bundles.

Next time: test long prompts and temperature 0 on every new model before writing a single
prompt for it.

## 3. LLM engineering

**Lesson: give each model role a kill criterion before measuring it, and actually use it.**

Example. SCRIBE (phi4-mini) produced a valid report on 16 of 29 incidents (0.55,
[0.38, 0.72]) in the Week 12 end-to-end run. The M4 rule, written before the run, said a role
below the bar is dropped. SCRIBE was switched off (`SCRIBE_ENABLED=false`) and the report is now
built by code from the facts JUDGE verified. That made the system faster (about 50 s less per
incident) and removed a source of unsupported text. The ablations in Week 13 showed the same thing
for JUDGE in the other direction: removing it changed none of the 40 test incidents, a result that
is reported, not hidden (docs/BENCHMARK.md).

Next time: write the per-role acceptance rule (schema-valid rate, latency, task metric) into the
contract test on the day the role is created.

## 4. Machine learning

**Lesson: a near-perfect score is a question about the data, not an answer.**

Example. Logistic regression reached test F1 0.995 on HDFS. The leakage check found only 519
distinct training count vectors and that 99.9% of test sessions repeat a training pattern. On the
115 test sessions with a pattern never seen in training, F1 is 0.88 [0.79, 0.96] for logistic
regression and 0.50 [0.39, 0.59] for the random forest. Both numbers are reported (docs/BASELINES.md); the second is the honest
estimate for new failure types. The same habit caught the BGL drift (77% of test events unknown
after the train cut), so BGL count-vector baselines were not reported as if they were comparable.

Next time: run the duplicate and novelty check right after the split, before any model.

## 5. Neural networks

**Lesson: a sequence model is limited by how a sequence is presented to it, not only by its
size.**

Example. The LSTM (62,733 parameters) reached validation F1 0.904 but test F1 0.714. Error analysis
showed that 463 of its 466 test misses are 2-event sessions that end early; with no end-of-session
token the model cannot see that a session stopped. Training also stalled (accuracy 0.35) until
windows were sampled in proportion to their count instead of one weighted pass over unique windows.
The test number was kept as measured, and the fix (an end-of-session token) was written down as a
new model name with its own single test run instead of re-tuning on the test set (docs/LSTM.md).

Next time: list which inputs the model can and cannot distinguish (short sessions, truncation,
unknown events) before training, and design the input for it.

## 6. Software engineering

**Lesson: reproducibility and failure handling have to be tested as features, with tests that
can fail.**

Example. The Week 15 reproduction check first reported a model as DIFFERENT although all metrics
were identical: the digest included the build timestamp in `features/meta.json`. The fix
(`BUILD_TIME_KEYS`) came with a test, and two later runs reproduced all 10 models exactly. In the
same week 15 small bugs were inserted on purpose into the newly tested code, plus the three a
CRITIC review proposed (a batch insert without ON CONFLICT, a removed status guard, a removed
per-source limit); each was caught by a test, which shows the tests check behaviour and not only
coverage (docs/TESTING.md, "Mutation checks"). The chaos runs found a real bug the unit tests had missed
(the bind-parameter limit above).

Next time: add the "insert the bug, watch the test fail" step to every new test from the first
week, not at the end.

## What would not be done again

- Comparing results from runs on a laptop that was busy with something else. Two identical 500k
  runs differed 1.5x in speed in Week 8; from then on benchmarks recorded free memory and Docker
  state and a disturbed run was repeated, not averaged.
- Keeping more than one large model loaded. Keeping JUDGE and SCRIBE resident pushed DETECTIVE
  into paging (104–274 s per incident); unloading after use gave 86–95 s.

## The decision that saved the most time

Fixing the evaluation protocol before the runs: one final test evaluation per model, enforced by
the test ledger and by `--final` flags that refuse a second run. No result had to be argued about
or redone because of a peeked-at test set, and the error-analysis fixes in Week 13 were kept
out of the headline numbers instead of being re-measured on the same incidents.

## For the owner (cannot be written by the assistant)

1. What surprised you most in each of the six areas?
2. Which part of the system can you still not explain without notes? (The Explain-Back list in
   docs/STATE.md is the starting point.)
3. Which of the lessons above do you disagree with, and why?
