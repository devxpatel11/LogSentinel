# LogSentinel: final evaluation report (Week 16, Q0)

*Student learning project, Weeks 0-16. Every number in this report comes from a committed file
named next to it; the "Claims and evidence" table in section 12 lists them. Intervals are 95%
(Wilson for proportions, bootstrap for F1 and PR-AUC) unless stated otherwise.*

**Read this first.** The datasets are public research logs (HDFS from 2008, BGL from a
supercomputer), not logs from a real LogSentinel user. The machine-learning methods are
established ones (PCA, Isolation Forest, logistic regression, random forest, an MLP and a
DeepLog-style LSTM), not new research. The language-model benchmarks are small (tens of items),
so their intervals are wide. Everything ran on one CPU-only laptop.

## 1. Problem and users

Small teams produce more logs than anyone reads, and often learn about an incident from a
customer. Rule-based alerts only catch failures someone anticipated; a language model asked to
"summarise the logs" produces fluent but unverified causes. LogSentinel is a self-hosted service
for such a team (one operator, one on-call developer): it ingests logs over an authenticated
API, learns what normal looks like, groups unusual activity into incidents, and asks local
language models to triage each incident, propose root causes that cite the exact log lines, and
check those citations, all without sending data to a hosted AI service.

The questions the project set out to answer, and the short answers:

| Question | Short answer (details in the section) |
|---|---|
| Can classical models and a small neural network detect anomalous HDFS sessions? | Yes on known patterns (F1 0.995), much less on novel ones (0.88 [0.79, 0.96] on 115 sessions) (§5) |
| Do local 3-8B models produce valid, grounded output reliably enough? | Three of four roles passed a pre-written 90% gate; the report writer failed and was replaced by code (§6) |
| How often does the whole system name the true root cause? | 9 of 24 held-out injected incidents first (0.38 [0.21, 0.57]), 16 of 24 in the top three (0.67 [0.47, 0.82]) (§7) |
| Can it take the target ingest load (20 clients, 2,500 lines/s offered) without losing data? | 2,508 lines/s with p95 148-190 ms and zero loss in 7 runs; 0 accepted lines lost in each of the 7 failure scenarios that sent lines (§8) |

## 2. Architecture

```
log shipper -> FastAPI /v1/ingest (API key, validation, size limits, redaction, idempotency)
            -> PostgreSQL (events) + Redis/RQ job
worker      -> parser (drain3) -> sessions -> features -> models -> scores (PostgreSQL)
analysis    -> live detection: flagged, settled sessions -> incident (evidence bundle, <= 40 lines)
            -> SCOUT (triage) -> runbook retrieval (pgvector + TF-IDF)
            -> DETECTIVE (<= 3 hypotheses citing line ids) -> JUDGE (checks each against its lines)
            -> report built by code from verified facts -> read API + web interface + feedback
```

Design rule throughout: **deterministic code for anything that can be computed** (parsing,
sessionisation, scoring, thresholds, grouping, redaction, validation of every model reply,
citation checks, retries, deadlines); language models only for triage, hypotheses and
verification. Every model reply must match a Pydantic schema (at most two retries), every cited
line id must exist in the bundle, no model has tools or can trigger an action, and when no model
answers in time the incident still gets a deterministic summary. Diagrams and component details:
README, docs/ORCHESTRATOR.md, docs/DB.md.

## 3. Data and licence

LogHub's HDFS_v1 (11,175,629 lines, 575,061 block sessions, 2.93% anomalous) and BGL
(4,747,963 lines, 7.34% alert lines), verified line by line against LogHub's table and by
SHA-256 (`docs/data.sha256`, `scripts/verify_data.py`). LogHub describes the datasets as freely
available for research or academic work and asks users to cite its paper [1]; the raw logs are
not redistributed here (docs/DATA.md). HDFS is split chronologically by session start
(60/20/20: 345,037 / 115,017 / 115,007 sessions); hyperparameters and thresholds were chosen on
validation, and each final model touched the test split once, enforced by an append-only test
ledger (`reports/baselines/test_ledger.jsonl`, `ml/evaluate.py --check-only`).

Two caveats that shape every ML number below: HDFS has only 519 distinct training count vectors
and 99.9% of test sessions repeat one of them (docs/BASELINES.md); BGL's templates drift so much
that 77% of test events are unseen in training, so BGL was used for parsing and triage, not for
the headline detector (docs/STATE.md decisions).

## 4. Parsing

A Drain-style parser [2] written in this project (`app/ml/simple_drain.py`) was compared with the
drain3 library on LogHub's 2,000-line labelled samples (docs/LOGS.md):

| Sample | Own parser | drain3 | Templates (own / drain3) |
|---|---|---|---|
| HDFS 2k, grouping accuracy | 0.9975 | 0.9975 | 16 / 14 |
| BGL 2k, grouping accuracy | 0.9685 | 0.9685 | 105 / 120 |

Both exceed the 0.90 target on HDFS. drain3 stays the pipeline default (maintained library,
same accuracy); the own parser is the learning artefact and an alternative.

## 5. Anomaly detection: classical models and neural networks

HDFS test split, 115,007 sessions of which 1,679 anomalous (docs/BASELINES.md, docs/LSTM.md,
docs/NN.md, docs/FUSION.md):

| Model | Test F1 [95% CI] | PR-AUC | Notes |
|---|---|---|---|
| Logistic regression (served) | **0.995** [0.993, 0.997] | 0.996 | TP 1,665 / FP 2 / FN 14 |
| Random forest | 0.977 | | |
| PCA (unsupervised) | 0.872 | | |
| Isolation Forest (unsupervised) | 0.175 | | |
| MLP, PyTorch, 3 seeds | 0.9953 (0.9952-0.9955) | 0.9997 | the same 14 misses as LR |
| LSTM next-template, DeepLog-style [3], 3 seeds | 0.714 (0.702-0.732); seed 0 [0.717, 0.750] | 0.688 | trained on normal sessions only |
| Fusion LR + LSTM | 0.973 | | worse than LR alone: paired difference -0.023 [-0.028, -0.017] |
| Random guess | | 0.0146 | the anomaly rate |

What these numbers do and do not show:

- **Mostly pattern recognition.** On the 115 test sessions whose count vector never appears in
  training, logistic regression's F1 is 0.88 [0.79, 0.96] (random forest 0.50 [0.39, 0.59]): the honest estimate for a
  new failure type, on a small sample. This matches Le and Zhang's warning that HDFS results
  overstate deployed performance [4].
- **The LSTM's blind spot is structural.** 463 of its 466 test misses are 2-event sessions that
  stop early; without an end-of-session token they look normal. Its false-positive rate rose
  from 0.14% (validation) to 0.37% (test) because a rare-but-normal ordering became 2.6 times
  more common.
- **Served:** logistic regression decides; the LSTM score is stored as extra evidence.
- **Neural-network foundations written by hand:** a scalar autograd engine (finite differences
  agree to 3.3e-9), a NumPy MLP with manual backpropagation (gradient check max relative error
  1.4e-7) and the PyTorch MLP matching it (docs/NN.md, `tests/test_micrograd.py`).

In the running system, 500,000 HDFS lines through ingest, parsing and scoring gave
251 TP / 0 FP / 1 FN on 14,765 complete blocks, with online scores identical to offline ones
(docs/PERFORMANCE.md, I3).

## 6. Language-model roles and their measured reliability

All models run locally in Ollama on CPU (16 GB model set; licences in docs/MODELS.md):

| Role | Model | Job | Reliability (n, interval) |
|---|---|---|---|
| SCOUT | llama3.2:3b | category, severity, needs analysis? | schema-valid 100% after <= 2 retries (60 calls, [89%, 100%] per temperature); held-out triage macro-F1 **0.650** [0.461, 0.743] on 109 bundles, below the 0.70 goal (docs/SCOUT.md) |
| DETECTIVE | qwen3:8b | up to 3 hypotheses citing line ids and runbooks | schema- and citation-valid 20/20 BGL dev bundles first try [0.84, 1.00] and 5/5 HDFS (docs/RAG.md); 30/30 in the end-to-end gate |
| JUDGE | gemma3:4b (another family) | supported / partial / unsupported per hypothesis, from the cited lines only | detects 21/30 seeded fabrications = **0.70** [0.52, 0.83]; false rejects 0/30 [0.00, 0.11]; weak on changed numbers (2/6) (docs/GATE_W12.md) |
| SCRIBE | phi4-mini | writes the report | **failed the pre-written gate**: 16/29 = 0.55 [0.38, 0.72] reports passed the fact check, below the 90% kill line, so the report is built by code |
| Embeddings | nomic-embed-text | runbook search (hybrid with TF-IDF) | held-out recall@5 0.942, MRR 1.000 on 25 queries (docs/RAG.md) |

End to end, the shipped three-role pipeline completed 30/30 dev incidents with all roles valid
(SCOUT 30/30, DETECTIVE 30/30, JUDGE 58/58 claims), median 86.5 s per incident
(docs/GATE_W12.md). Two lessons from this phase: a model's output being *valid* (schema,
citations) is cheap to guarantee in code; its output being *right* is not, and must be measured
separately (§7).

## 7. Fault-injection benchmark and ablations

A small shop application with Postgres, Redis, a pricing service and a network proxy (`demo/`)
was broken in 8 ways (database stopped, CPU stress, out-of-memory kill, network latency, database
disk full, a wrong database host in the configuration, the pricing service returning 503, and the
connection pool exhausted by a table lock), 5 runs each, with a ground-truth cause
and a keyword rubric written before any run. Runs 1-2 were development, runs 3-5 the held-out
test, evaluated once (benchmark/SPLIT.md, docs/BENCHMARK.md).

| Measure | Result | n | Interval |
|---|---|---|---|
| Faults detected (window detector) | 40/40; 0 of 464 healthy 30-s windows flagged; median 17.7 s to detection | 40 incidents, 3.9 h healthy | false positives [0, 0.82%] per window |
| Root cause first (top-1), held-out | **9/24 = 0.38** | 24 | [0.21, 0.57] |
| Root cause in the top three | **16/24 = 0.67** | 24 | [0.47, 0.82] |
| Category correct | 5/24 = 0.21 | 24 | |
| Without runbook retrieval | top-1 13/24, top-3 15/24 | 24 | McNemar p = 0.125: no measurable difference |
| Without JUDGE | identical to the full system on all 40 incidents | 40 | |

Every presented hypothesis (342 rows) was checked by hand against the rubric; that check was done
by the assistant under a rule fixed before the test run (agreement with the rubric kappa 0.76),
which is a disclosed bias (§11). The error analysis of all 15 top-1 misses
(docs/ERROR_ANALYSIS.md) found the first failing stage: retrieval 9, detection or harness 4,
hypothesis 2. JUDGE marked every wrong first hypothesis "supported": it checks whether the cited
lines support a claim, not whether the claim is the cause rather than a symptom. Two fixes were
chosen but **not applied**, because measuring them honestly needs new incidents (about 7 h of
collection plus 1 h of CPU per configuration); the headline numbers are those of the frozen
configuration.

## 8. Performance and reliability

**Ingest under load** (Week 15, docs/PERFORMANCE.md): 20 concurrent clients, each sending 500
real HDFS lines every 4 s for 5 minutes (2,500 lines/s offered). With one API process the p95
acknowledgement was 660 ms (target < 200 ms). Profiling found two causes (one Python process for
all requests; one INSERT per row); after running 4 processes, a single bulk insert per batch and
cheaper redaction, **all 7 runs met all targets**: 2,507-2,508 lines/s, p95 148-190 ms (median
172 ms in-network, 178 ms through Docker's port forwarding), 0 errors, 0 lost lines.

**Failures** (Week 4 and Week 15, docs/RELIABILITY.md), each with real data and a client that resends
with the same idempotency key:

| Scenario | Lost accepted lines | Recovery |
|---|---|---|
| Worker killed, Redis restarted (50,000 lines each, Week 4) | 0, 0 duplicates | automatic |
| Redis stopped 60 s (400,000 lines) | 0 | automatic; ingest went on |
| Redis slow (paused every 2 s) / Redis out of memory (200,000 lines each) | 0 / 0 | automatic (Docker restarts the worker) |
| Postgres restarted twice (200,000 lines) | 0 | clients got 503 + Retry-After and resent |
| Postgres disk full (100,000 lines) | 0 | 503 until space was freed (manual) |
| Ollama unreachable inside DETECTIVE | n/a | incident ended as `fallback` with a deterministic summary in about 10 s |
| Analysis worker killed inside DETECTIVE | n/a | reclaimed after 30 min, then completed |

Four defects found by these tests were fixed with regression tests: a Redis outage made every
request wait up to 11.6 s (circuit breaker); a database outage returned 500 instead of 503;
live detection stalled for good on an incident with more than 32k sessions (bind-parameter
limit); a reclaimed analysis could be overwritten by the late original (fencing).

## 9. Security

Threat model, OWASP Top 10 for LLM Applications 2026 mapping and web checklist in
docs/SECURITY.md. Highlights: log lines are treated as attacker-controlled text; lines that read
like orders to an AI are withheld from the models; the report is built by code from verified
fields. On 10 hand-written injection logs the code-built report never changed and no injected
line was accepted as evidence (LLM-backed suite: 61 tests passed with the real models); 3 of 10
harder evasions (another language, forged log lines) still change SCOUT's category. API keys are
stored as SHA-256 hashes; the interface has no JavaScript, a CSP of `script-src 'none'`, a signed
HttpOnly SameSite=Strict cookie and CSRF tokens; containers run as a non-root user. `pip-audit`
found 35 advisories in 2 packages, fixed by upgrades; the re-run at the Week 15 gate found one new
advisory (pillow, a crash on crafted TIFF images, no fix released yet), accepted because pillow
is only a development dependency and is absent from the running images (reports/security/). Redaction is regex-based
with 7 documented gaps.

## 10. Reproducibility and testing

- `make reproduce` (`ml/reproduce.py`) verifies the input checksums (an altered copy stops the
  run, exit 2), rebuilds sessions and features (identical to the canonical ones), retrains every
  final model from its frozen configuration and seed, and checks test F1 against the ledger:
  in two consecutive runs every model (4 classical, 3 MLP seeds, 3 LSTM seeds) matched the
  reported F1 to the last digit, largest difference 0.0 (tolerance +-0.01), about 9 minutes per run. Environment pinned in `requirements-lock.txt` (docs/REPRODUCE.md).
- Tests: 552 passed in each of five consecutive full runs, 96% line coverage of `app/`;
  15 deliberate bugs inserted, each caught (docs/TESTING.md). CI runs the suite on every push.
- **Fresh clone (Week 16 Q-CHECK, docs/checks/week16.txt).** The repository was cloned into a
  new folder and only README.md and docs/DEPLOY.md were followed. This found three defects,
  each fixed with a regression test that fails on the old code: the production `migrate` and
  worker containers lacked `UI_SECRET`, so nothing started; the README's `/ui` link was a 404;
  and one test timed a one-time library import, so it failed on a new install. After the fixes
  the stack came up healthy and analysed the 5 incidents raised by 20,000 sample lines (all
  `done`, language models `ok`, 74-234 s each); in the clean environment installed from
  `requirements-lock.txt`, 565 tests passed (21 skipped: live-model suites and locally built
  files; 8 expected failures for documented limits); a third `make reproduce` matched every
  F1 exactly (1,766 s on this run).

## 11. Limits (what this project does not show)

1. **Research data, near-duplicate patterns.** HDFS results mostly measure recognising known
   patterns (519 distinct training vectors); on 115 novel sessions F1 is 0.88 [0.79, 0.96]. Nothing here was
   tested on production logs.
2. **Small, single-application RCA benchmark.** One demo shop, 8 fault types, 24 held-out
   incidents: top-1 0.38 [0.21, 0.57]. Neither runbook retrieval nor JUDGE improved it
   measurably. The hand check of all answers was done by the assistant, not by an independent
   person; the owner's re-check is pending.
3. **Known fixes not applied.** The two fixes from the error analysis were not evaluated, so the
   benchmark numbers describe the frozen configuration only.
4. **Model weaknesses.** SCOUT's held-out macro-F1 (0.650) is below its 0.70 goal; JUDGE misses
   changed numbers (2/6) and cannot tell a cause from a symptom; SCRIBE failed its gate and is
   off; 3/10 injection evasions change SCOUT's category.
5. **CPU-only latency.** Analysis takes minutes per incident (median 146 s on the benchmark,
   830-863 s for the Week 15 chaos incidents while the laptop was under load), with one analysis worker;
   a burst of incidents queues (bounded: at most 50 waiting, 10 per source).
6. **Load results are narrow.** Throughput was measured only at the offered rate (2,500 lines/s),
   not at saturation; the worst p95 was 190 ms, 5% under the target; processing runs at about
   1,250 lines/s, so a sustained 2,500 lines/s would grow the queue; measured on a 14-core
   laptop, not on the 4-core machine of the acceptance criterion.
7. **Recovery gaps.** After a worker crash an incident waits 30 minutes before it is reclaimed;
   there is no free-disk alert (a full disk stops ingest with 503 until someone frees space).
8. **Deployment scope.** Single tenant; no TLS inside the app (a reverse proxy is required for
   network use); no hosted deployment was tested; the 8 GB model set is untested.
9. **Owner items not done by the time of writing:** the three usability sessions with real
   people (only a heuristic review exists), the demo video, a newcomer following the README
   alone (the assistant's fresh-clone check is not a substitute), the ATLAS release decision
   and the v1.0 tag.

## 12. Claims and evidence

| Claim | Evidence |
|---|---|
| Logistic regression test F1 0.995 [0.993, 0.997] on 115,007 HDFS sessions | docs/BASELINES.md; reports/baselines/test_ledger.jsonl |
| F1 0.88 [0.79, 0.96] on the 115 novel test sessions (38 anomalous) | reports/baselines/HDFS_leakage_checks.json (`ml/training/leakage_checks.py`); docs/BASELINES.md |
| LSTM F1 0.714 (3 seeds 0.702-0.732); 463/466 misses are truncated sessions | docs/LSTM.md; `ml/training/lstm_gap_analysis.py` |
| Parser grouping accuracy 0.9975 (HDFS 2k) | docs/LOGS.md; `ml/training/eval_parser.py` |
| SCRIBE 16/29 below the 90% gate; three roles valid 30/30 end to end | docs/GATE_W12.md; reports/e2e/ |
| JUDGE 21/30 [0.52, 0.83] fabrications detected, 0/30 [0.00, 0.11] false rejects | docs/GATE_W12.md; benchmark/judge/ |
| Top-1 9/24 [0.21, 0.57], top-3 16/24 [0.47, 0.82] on held-out incidents | docs/BENCHMARK.md §5; reports/benchmark/results.json |
| No measurable benefit from retrieval or JUDGE | reports/benchmark/results.md (ablations) |
| 7 load runs: 2,508 lines/s, p95 148-190 ms, 0 lost | docs/PERFORMANCE.md; reports/perf/report_w15*.json |
| 0 accepted lines lost in every chaos scenario | docs/RELIABILITY.md; reports/reliability/ |
| Fallback summary with Ollama unreachable | reports/reliability/chaos_llm_ollama-stop.json; docs/checks/week14.txt |
| Injection: report unchanged by 10/10; 3/10 evasions change SCOUT | docs/SECURITY.md; tests/test_injection*.py |
| pip-audit: 0 after upgrades; 1 later pillow advisory accepted (not in the images) | reports/security/; docs/SECURITY.md |
| Reproduction within +-0.01 F1 on two runs | reports/reproduce/; docs/REPRODUCE.md |
| 96% coverage; 15 inserted bugs caught | reports/coverage/week15.txt; docs/TESTING.md |
| Fresh clone healthy from the README after 3 fixes; 565 tests passed; third reproduction exact | docs/checks/week16.txt |

## 13. Acceptance criteria (masterbook Appendix C)

| # | Criterion | Status | Measured |
|---|---|---|---|
| 1 | Parser accuracy reported, >= 0.90 on HDFS | met | 0.9975 (both parsers) |
| 2 | 3 classical models + MLP + LSTM on one chronological split, bootstrap CIs, test once | met | §5; ledger check passes |
| 3 | micrograd and NumPy MLP, gradient check, PyTorch matches | met | docs/NN.md; tests |
| 4 | >= 1,000 lines/s, p95 < 200 ms on a 4-core laptop; zero loss across restarts | met on the reference laptop (14 cores), not tested on 4 cores | 2,508 lines/s, p95 148-190 ms; 0 lost |
| 5 | >= 95% schema-valid per role after <= 2 retries | met for SCOUT, DETECTIVE, JUDGE; SCRIBE failed (16/29) and is off | §6 |
| 6 | >= 95% of DETECTIVE citations resolve | met: invalid citations are rejected in code; 20/20 and 30/30 bundles valid | §6 |
| 7 | JUDGE detects >= 70% of 30 seeded fabrications; false rejects reported | met at the threshold: 21/30 = 0.70 [0.52, 0.83]; 0/30 false rejects | §6 |
| 8 | Top-1 / top-3 with intervals; ablations | reported | §7 |
| 9 | With Ollama stopped: incident, deterministic summary, banner | met | §8; docs/checks/week14.txt |
| 10 | Injection does not change outputs; escaped UI; hashed keys; OWASP mapping | met with disclosed gaps (3/10 evasions change SCOUT's category) | §9 |
| 11 | make reproduce within +-0.01 F1 twice; checksums verified | met: 2 runs, largest difference 0.0; checksums verified (tamper test exits 2) | §10 |
| 12 | CI green; fresh clone healthy from README; report, model cards, video, tag | partly met: CI green; fresh clone healthy from README and DEPLOY.md after the 3 fixes it found; report, model cards (docs/MODEL_CARDS.md), security and data notes exist; **demo video and v1.0 tag not done (owner actions)** | §10, docs/checks/week16.txt |

## 14. Future work

- Evaluate the two error-analysis fixes on newly collected incidents.
- An end-of-session token for the LSTM (a new model name with its own single test evaluation).
- A second demo application and real (consented) logs to test transfer.
- A cause-versus-symptom check, which JUDGE does not do.
- A free-disk alert and a shorter, heartbeat-based reclaim for crashed analysis workers.

## 15. Use of AI assistance (disclosure)

The project followed a masterbook that marks each task L0 (student writes it), L1 or L2
(assistant may help). The owner delegated the L0 tasks to the coding assistant (Claude Code)
and keeps the Explain-Backs, quizzes, weekly ATLAS checks and tags. L0 tasks completed by the
assistant: C2 redaction, D0 hand parsing, D1 SimpleDrain, F0 evaluation fundamentals, F4
overfitting experiment, G0 micrograd, G1 NumPy MLP, G4 initialisation experiments, H0 DeepLog
design, H2 LSTM training, J1 attention by hand, J4 context experiments, K3 triage labels, L0
runbook corpus, N4 error analysis (and the benchmark hand check), O3 (protocol and heuristic
review only; the sessions are not done), Q0 this report, Q3 the demo script (the video is
not recorded) and the Q4 retrospective draft (docs/RETROSPECTIVE.md, written from the project
record; the owner's own answers are still open). A5 (self-diagnostic) was not done. Development reviews by local models (CRITIC,
TESTER, ATLAS-style prompts on qwen3:8b and others) are saved verbatim in docs/agents/reviews/
and were triaged, not followed blindly.

## References

1. Jieming Zhu, Shilin He, Pinjia He, Jinyang Liu, Michael R. Lyu. "Loghub: A Large Collection
   of System Log Datasets for AI-driven Log Analytics." ISSRE 2023. https://arxiv.org/abs/2008.06448
2. Pinjia He, Jieming Zhu, Zibin Zheng, Michael R. Lyu. "Drain: An Online Log Parsing Approach
   with Fixed Depth Tree." ICWS 2017.
3. Min Du, Feifei Li, Guineng Zheng, Vivek Srikumar. "DeepLog: Anomaly Detection and Diagnosis
   from System Logs through Deep Learning." ACM CCS 2017.
   https://acmccs.github.io/papers/p1285-duA.pdf
4. Van-Hoang Le, Hongyu Zhang. "Log-based Anomaly Detection with Deep Learning: How Far Are We?"
   ICSE 2022. https://arxiv.org/abs/2202.04301
5. Margaret Mitchell et al. "Model Cards for Model Reporting." FAT* 2019.
   https://arxiv.org/abs/1810.03993
6. OWASP Top 10 for Large Language Model Applications (2026 list), as mapped in docs/SECURITY.md.
