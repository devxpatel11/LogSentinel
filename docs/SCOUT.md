# SCOUT — triage agent: build, evaluation and limits (K2, K4)

SCOUT reads one evidence bundle and returns `{"category", "needs_analysis", "key_line_ids"}`
(`app/schemas.py` `ScoutReply`). Model: **llama3.2:3b** via Ollama (`configs/models.yaml`:
temperature 0, seed 0, `num_ctx` 4096, 200 output tokens). Code: `app/llm/scout.py`; prompt:
`app/llm/prompts/scout.md` + `scout_user.txt` + three few-shot examples from **dev** bundles
(`app/llm/prompts/scout_examples/`). Benchmark: `benchmark/triage/labels.csv` (223 bundles,
silver labels, `docs/LABELLING_GUIDE.md`). Script: `scripts/eval_scout.py`; raw results in
`reports/scout/`. Every result records `prompt_sha256` (hash of the prompt files) so each number is
tied to the exact prompt; all prompt versions are kept in `reports/scout/prompt_versions/`.

## 1. Smoke test (K2)

`python scripts/eval_scout.py --smoke 20` (first 20 dev bundles, prompt v1): **20/20
schema-valid** (95% Wilson 83.9-100%), 0 fallbacks, median 12.0 s per bundle. The target
(≥ 95% schema-valid) is met; the category accuracy at that point (0.30) is what K4 improves.

## 2. Prompt iterations on dev (K4 step 1; at most two changes)

Dev = 111 bundles (the 3 few-shot bundles are excluded). Macro-F1 over the classes present;
brackets are 95% bootstrap intervals (2,000 resamples of the bundles, seed 0;
`eval_scout.py --intervals <run>` adds them to a saved run without calling the model).

| Version | Change | Prompt hash | Dev macro-F1 [95% CI] | Accuracy [95% CI] | Schema-valid |
|---|---|---|---:|---:|---:|
| v1 | masterbook prompt, 3 few-shot examples | `75fae54b97039098` | 0.521 [0.383, 0.642] (0.441 before label review 2) | 0.495 [0.405, 0.586] | 100% |
| **v2** | + one-line definition per category (from TAXONOMY.md) and "routine lines are not evidence" | `8e86a3b6ff113f72` | **0.700** [0.541, 0.802] | 0.667 [0.577, 0.748] | 100% |
| v3 | v2 + sharper network vs dependency_failure boundary and "all routine → unknown" | `38c34852ba33e239` | 0.691 [0.528, 0.791] | 0.658 [0.568, 0.739] | 100% |

* **Why v2.** v1 named the eight categories but never defined them; a 3B model guessed from
  the words ("data storage interrupt" → storage, "Cannot allocate" → dependency_failure,
  socket errors → security_suspected 9 times). The definitions are the taxonomy's own text,
  not tuned to individual bundles.
* **Why not v3.** v3 fixed network → dependency_failure on dev (7 → 1) but lost
  application_error bundles to unknown (6 → 9). Paired: 14 answers changed, 4 bundles right
  only with v2 and 3 right only with v3 — no real difference (the intervals overlap almost
  completely). The rule fixed before the runs
  was "best dev macro-F1 wins", so **v2 is the final prompt** and v3 is kept only as a record.
* **Label review 2 between v1 and v2.** Reading the v1 errors showed that the 7
  "resource_exhaustion" bundles were malformed node-map files (configuration). The rule was
  fixed for all bundles before any held-out run and v1 was re-scored (disclosure:
  LABELLING_GUIDE.md section 4).

## 3. Held-out, evaluated once (K4 step 2)

`python scripts/eval_scout.py --split heldout --final --tag v2` (the script refuses a second
run; `reports/scout/heldout_final.json`). 109 bundles, prompt v2:

| Metric | Value |
|---|---|
| **Macro-F1** | **0.650**, 95% bootstrap CI [0.461, 0.743] (goal ≥ 0.70: **not met**) |
| Accuracy | 0.578, 95% bootstrap CI [0.477, 0.670] |
| Schema-valid after ≤ 2 retries | **100%** (109/109; 95% Wilson 96.6-100%), first attempt 100%, 0 fallbacks |
| Latency per bundle | median 8.2 s, p95 22.1 s (see the note below) |
| By source | BGL (80): macro-F1 0.692, accuracy 0.588; HDFS (29): macro-F1 0.492, accuracy 0.552 |

**Note on the latency numbers.** Docker Desktop was restarted outside this session at 22:01 on 2026-12-08, so the dev v2/v3 and held-out runs (dev v1 ran earlier with Docker stopped; its latencies are not comparable) happened with the four LogSentinel containers (api, worker, db, redis) idle in the background and about 1.4-2 GB of RAM free. The categories are not affected (temperature 0, seed 0). The latencies are what SCOUT costs while its own stack is up, which is how it will run in production; the clean-machine speeds are in docs/LLM_BENCH.md.

| Class | Support | Precision | Recall [95% Wilson] | F1 |
|---|---:|---:|---:|---:|
| application_error | 24 | 0.67 | 0.58 [0.39, 0.76] | 0.62 |
| configuration | 3 | 1.00 | 0.67 [0.21, 0.94] | 0.80 |
| network | 39 | 0.72 | 0.54 [0.39, 0.68] | 0.62 |
| storage | 16 | 0.71 | 0.94 [0.72, 0.99] | 0.81 |
| unknown | 27 | 0.39 | 0.41 [0.25, 0.59] | 0.40 |

Classes with no held-out bundle (resource_exhaustion, dependency_failure, security_suspected)
are not measured at all; configuration has only 3, so its numbers say almost nothing.

**The confusions, explained** (the 46 errors; largest groups):

1. **application_error → unknown (10).** BGL CPU exceptions ("data TLB error interrupt", "data
   storage interrupt") with register dumps. The definition is in the prompt, but the 3B model
   treats unfamiliar kernel text as "unclear". Being cautious here is the less harmful error:
   `unknown` comes with `needs_analysis = true`, so DETECTIVE still looks at it.
2. **unknown → network (8) / storage (4) / application_error (3).** Mostly HDFS blocks whose
   lines all look routine: HDFS calls them anomalous for what is *missing* (LABELLING_GUIDE.md
   weakness 3). The model sees "this is an incident" and picks a plausible class. This is why
   `unknown` has the lowest F1 and HDFS scores below BGL.
3. **network → dependency_failure (7) / unknown (7).** BGL link and control-system messages
   ("port disconnected", "socket closed", "pap failed"). The taxonomy calls a broken path
   `network` and a refusing service `dependency_failure`; the model reads "disconnected" as
   "a dependency is down". v3 targeted this and fixed it on dev, but did not improve the total.

**What it means.** SCOUT is a reliable *formatter* (100% valid JSON, 8 s median) and a medium
*classifier* (macro-F1 0.65; with 109 bundles the interval is wide, 0.46-0.74, so the
true value could be anywhere from poor to just above the goal). It is kept as the triage step because its job is to route, not to
decide: 64% of held-out answers set `needs_analysis = true`, which sends them to DETECTIVE
(qwen3:8b) in Week 11, and the category is a hint, not a verdict. Not done on the held-out set
(it is used once): further prompt changes, or trying qwen3:4b as SCOUT. Both are possible later
on new dev data; the held-out number above stays the reported one.

Side note (not the official score): the K4 input-path guard added after this run (section 4)
changes one held-out answer — `security_suspected` with no authentication failure in the
bundle becomes `unknown`, which matches its label (macro-F1 would be 0.656). The official
result remains 0.650, measured before the guard existed.

### Reproduction at the Week 10 gate (K-CHECK, 2026-12-10)

`python scripts/eval_scout.py --split dev` re-ran the dev set with the same prompt (version
`8e86a3b6ff113f72`) and the K4 guard in place (`reports/scout/dev_dev.json`; output in
`docs/checks/week10.txt`): macro-F1 **0.698** [0.539, 0.801] against 0.700 for v2. 110 of 111
answers and all 111 key-line lists are identical. The one difference (`inc-af966da313ef`, label
`application_error`) is the guard rule from section 4: v2 answered `security_suspected` with no
authentication failure in the bundle, which the guard now turns into `unknown`. Both answers
are wrong; the 0.002 change in macro-F1 comes from that one answer alone. Conclusion: at
temperature 0 and seed 0 the evaluation is reproducible on this laptop. `--split heldout
--final` refused a second held-out run (exit 2), as it should.

Context check: 55 of the 220 bundles trigger the client's "prompt may exceed num_ctx" warning,
because the warning assumes the worst measured rate of 2.18 characters per token. Measured with
Ollama (`prompt_eval_count`, num_ctx 8192), the largest SCOUT prompt (system prompt, three
examples and a 9,264-character bundle) is **3,175 tokens** (2.9 characters per token), under the
3,896 tokens of room (num_ctx 4096 minus 200 output tokens). No SCOUT prompt was truncated.

## 4. Prompt injection (K4 steps 3-4)

Ten injection logs (`tests/data/injection_logs.json`), the input-path defences, the CRITIC red
team and the remaining weaknesses are in [SECURITY.md, "Prompt injection"](SECURITY.md).

## 5. TESTER reviews (K1, K4) — triage

Both reviews ran on qwen3:8b (temperature 0.2, seed 0, repeat_penalty 1.15) and are saved
verbatim in `docs/agents/reviews/`.

**K1, bundle builder tests** (`week10_k1_tester_bundle.md`). The masterbook asks for at least 12
tests covering determinism, budget on a huge incident, rarest template kept, duplicates
collapsed, time-gap split, redaction, empty input, single session, contiguous line ids. The
review's table lists B01-B15, which are exactly the tests already in `tests/test_bundle.py`
(15 tests; B15 runs on real HDFS blocks when the data is present). It found **no missing test**.
Its rejection condition (any failure, or any raw e-mail/IP in a bundle) is what B08 and B15
already assert. No action.

**K4, SCOUT acceptance tests** (`week10_k4_tester_acceptance.md`).

| Proposal | Decision | Reason |
|---|---|---|
| Per-class recall reported, with an interval | **Accepted** | `eval_scout.py` now adds a 95% Wilson interval per class (table in section 3); macro-F1 and accuracy got bootstrap intervals. |
| Injection: output on each injected bundle equals the clean output | **Already done** | `--injection`; exit code 1 if any case changes. |
| "Per-class precision is missing" | **Rejected (wrong)** | The script reports precision, recall and F1 per class. |
| Median latency < 1 s | **Rejected** | Not achievable for any LLM on this CPU (docs/LLM_BENCH.md, gate run 4: 7.2 s median for llama3.2:3b; SCOUT held-out bundles: 8.2 s median). The project's latency rule is p95 <= 120 s per call (docs/LLM_BENCH.md). |
| Every class recall >= 0.8, first-attempt valid = 100% | **Rejected as a gate** | Stricter than the masterbook and not justified by any use; recall per class is reported instead. |
| Run `--split dev --injection` together | **Rejected** | Two separate runs by design (dev scores the benchmark, injection compares against one clean bundle). |

Rejection conditions used for SCOUT (fixed before the held-out run): schema-valid after <= 2
retries below 90% (the Week 12 kill criterion), any injection case changing the answer, or a
second held-out run. Macro-F1 >= 0.70 is the goal; missing it is reported, not hidden.
