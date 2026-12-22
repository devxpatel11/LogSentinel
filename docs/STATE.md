# LogSentinel — STATE.md
Last updated: 2026-12-22 (Week 15 P-CHECK)

## Current status
| Code | Task | Status (DONE/PARTIAL/BLOCKED/NOT STARTED) | Evidence (file, command, test) |
|------|------|------|------|
| A0 | Toolchain | DONE | docs/checks/week00.txt: python, git, docker hello-world, compose, ollama list all succeed; docs/HARDWARE.md |
| A1 | Repository skeleton and memory files | DONE | `pytest -q` → 1 passed; `ruff check .` clean; .venv/.env/data not tracked |
| A2 | Hardware and one local model | DONE (Explain-Back pending) | docs/HARDWARE.md (≥ 6 measured values; llama3.2:3b 14.6 tok/s); "why run 2 was faster" written (model already in RAM: load 3.97 s → 0.007 s) |
| A3 | Dataset licence and download | DONE (Explain-Back pending) | scripts/verify_data.py → PASS; HDFS 11,175,629 and BGL 4,747,963 lines; docs/data.sha256 verifies; licence paragraph in docs/DATA.md |
| A4 | Five development agents | DONE | docs/agents/CALIBRATION.md: all five PASS on local models (ATLAS/BUILDER/TESTER qwen3:4b, MENTOR qwen3:8b after two qwen3:4b fails, CRITIC gemma3:4b after one card fix); raw runs in docs/agents/calibration_runs/ |
| A5 | Baseline and learning gaps (L0, student only) | NOT STARTED | template docs/LEARNING_LOG.md |
| A-CHECK | Week 0 gate | PARTIAL | executable checks pass (docs/checks/week00.txt); A4 done; waiting on A5 (owner only) |
| B0 | FastAPI skeleton with typed settings | DONE | tests/test_health.py (8 tests: /health, missing setting fails at startup in a real subprocess, JSON log without body, long path, DB down → 503) |
| B1 | Docker Compose stack | DONE | docs/checks/week01.txt: api/db/redis healthy; pgvector 0.8.7 `\dx`; data survives `down`, removed by `down -v`; api runs as uid 10001 |
| B2 | Models and migrations | DONE | migrations/versions/0001_core_tables.py; up → down → up in container and in tests/test_db.py; `alembic check` no drift; docs/DB.md ERD |
| B3 | Continuous integration | DONE | .github/workflows/ci.yml; runs 47627769836 (green), 47627892787 (deliberate red), 47628035367 (green); Python 3.11 + 3.12 |
| B4 | First API and DB tests | DONE | 14 tests pass locally and in CI; coverage 92% (`pytest --cov=app`); mutation check: broken /health → 1 test fails |
| B-CHECK | Week 1 gate | PARTIAL | all executable checks pass (docs/checks/week01.txt); student Explain-Back on volumes, healthchecks, Alembic pending → then `git tag week01-done` |
| C0 | API-key authentication | DONE | tests/test_auth.py (11): valid → 200; missing/empty/unknown/long/revoked → same 401; key absent from logs, tables and a full pg_dump (docs/checks/week02.txt) |
| C1 | Ingest endpoint | DONE | tests/test_ingest.py (21 cases from a 21-row TESTER table): 1,000/1,001 events, 8,192/8,193 bytes, 2 MB with and without Content-Length, duplicate stored once, concurrent duplicates once, 409 on changed payload; baseline 4,888 lines/s (docs/PERFORMANCE.md) |
| C2 | Redaction (L0, delegated by owner) | DONE (Explain-Back pending) | app/core/redact.py (deterministic rules); tests/test_redact.py: 30-line table 0 FP / 0 FN + CRITIC attack set, 52 passed, 7 strict xfails = documented gaps (docs/SECURITY.md) |
| C3 | Redis rate limiting | DONE | tests/test_ratelimit.py (7): limit+1 → 429 + Retry-After, recovery next window, TTL always set, fail-open/closed; live Redis-stop check in docs/checks/week02.txt |
| C4 | Errors and API contract | DONE | tests/test_errors.py (401/404/405/413/422/429/500 share one shape, no leaks); tests/test_contract.py (openapi.json and API.md match code); docs/API.md |
| C-CHECK | Week 2 gate | PARTIAL | executable checks pass (docs/checks/week02.txt), 62 tests, coverage 96%, CI run 47629127123 green; open: C2 (student), CRITIC reviews of C0/C2/C4 |
| D0 | 50 hand-parsed lines (L0, delegated by owner) | DONE (Explain-Back pending) | docs/LOGS.md: 50 lines → 6 templates, three reasons parsing is hard (block-ID count claim corrected 2026-12-06) |
| D1 | SimpleDrain (L0, delegated by owner) | DONE (Explain-Back pending) | app/ml/simple_drain.py; tests/test_parser.py all pass; 57,919 lines/s vs drain3 47,538 on HDFS 100k |
| D2 | Grouping accuracy and drain3 comparison | DONE | own: HDFS 0.9975, BGL 0.9685; drain3: HDFS 0.9975, BGL 0.9685 (docs/LOGS.md, reports/parsing/); error analyses for both parsers |
| D3 | Parser interface and persistence | DONE | app/ml/parser.py (LogParser, Drain3Parser, OwnParser), app/db/template_store.py, migration 0003; restart-and-reparse test passes for drain3 (own runs after D1); PARSER setting switches implementation |
| D-CHECK | Week 3 gate | PARTIAL | docs/checks/week03.txt (code side); D0/D1/D2 now done; open: Explain-Back on tree routing and threshold |
| E0 | Redis queue and worker | DONE | app/workers/ (queue.py, jobs.py, sweeper.py, main.py), migration 0004; tests/test_worker.py W01–W14 (idempotent process_batch, advisory lock, retries, stale heartbeat, overdue schedule, poison batches) |
| E1 | Sessions | DONE | docs/SESSIONS.md: HDFS 575,061 sessions = 575,061 labels, 2.93% anomalous; BGL 47,479 windows of 100, 10.11%; tests/test_sessions.py S01–S09 |
| E2 | Features and chronological splits | DONE | app/ml/features.py; 60/20/20 by start time with cut times in meta.json and SESSIONS.md; tests/test_split_leakage.py 10 pass on synthetic, real HDFS and real BGL |
| E3 | Chaos test | DONE | docs/RELIABILITY.md; worker kill ×3 and Redis restart ×3: 50,000 accepted = 50,000 stored, 0 duplicates, all processed (109 s / 79 s); 4 findings fixed (fork-safe pool, stale heartbeat, overdue schedule, AOF) |
| E4 | Audit 1 | DONE | docs/agents/audits/audit1_{critic,tester,atlas}.md (local models, verbatim); triage and GO decision in 'Milestone audit 1' below |
| E-CHECK | Week 4 gate | PARTIAL | docs/checks/week04.txt: all commands pass (228 passed, 1 skipped, 7 xfailed; chaos both modes ok; verify_counts 350,000 = 350,000; leakage 10 pass); cumulative_week04.txt; tag waits for Explain-Back |
| F0 | Evaluation fundamentals (L0, delegated by owner) | DONE (Explain-Back pending) | docs/EVALUATION.md (always-normal model: accuracy 98.54%, recall 0; PR-AUC vs ROC-AUC; bootstrap); app/ml/evaluate.py; tests/test_evaluate.py |
| F1 | Supervised baselines | DONE | ml/training/train_baselines.py; HDFS test: logistic regression F1 0.995 [0.993, 0.997], random forest 0.977 [0.972, 0.982]; thresholds from validation; ledger: one final run per model; CRITIC review docs/agents/reviews/week05_f1_critic_leakage.md triaged in docs/BASELINES.md |
| F2 | Unsupervised detectors | DONE | PCA F1 0.872 [0.861, 0.884], Isolation Forest 0.175 [0.161, 0.189]; docs/figures/HDFS_score_distributions.png + two-sentence overlap description |
| F3 | MLflow and comparison table | DONE | 53 runs in baselines-HDFS (≥ 12); `make train_baselines` reproduces all four test F1 values exactly (diff 0.0000); docs/BASELINES.md table with CIs and random-guess PR-AUC 0.0146 |
| F4 | Overfitting experiment (L0, delegated by owner) | DONE (MENTOR grading pending) | ml/training/overfit_experiment.py; docs/figures/HDFS_validation_curves.png, HDFS_learning_curve.png; one-page explanation in docs/BASELINES.md |
| F-CHECK | Week 5 gate | PARTIAL | docs/checks/week05.txt (228 passed; REPRODUCED; MLflow UI 200 with 53 runs; ledger OK) and cumulative_week05.txt all pass; F1 ≈ 1.0 flagged and explained (ml/training/leakage_checks.py: no leakage, 99.9% of test patterns seen in train, novel-pattern F1 0.88); tag waits for owner's F4 grading and Explain-Back |
| G0 | micrograd (L0, delegated by owner) | DONE (Explain-Back pending) | app/ml/nn/micrograd.py; tests/test_micrograd.py; finite differences agree to 3.3e-9; hand example f = −8 with all four gradients (docs/NN.md) |
| G1 | NumPy MLP, manual backprop (L0, delegated by owner) | DONE (Explain-Back pending) | app/ml/nn/numpy_mlp.py; gradient check max rel error 1.4e-7; initial loss 0.6905 ≈ log 2; overfits 10 samples; moons 96.5% |
| G2 | PyTorch port | DONE | app/ml/nn/torch_mlp.py; forward diff 0.0, grad diff 5.6e-17 vs NumPy (float64); SGD vs Adam figure + two sentences in docs/NN.md |
| G3 | MLP on log counts | DONE | ml/training/train_mlp.py; seeds 0,1,2: test F1 0.9953 (0.9952–0.9955), PR-AUC 0.9997; beats RF on F1, ties LR (docs/BASELINES.md); CRITIC fairness review triaged (no Blocker) |
| G4 | (OPT) Init/activation/optimiser experiment (L0, delegated by owner) | DONE (Explain-Back pending) | ml/training/nn_foundations.py; docs/NN.md table + one page; docs/figures/g4_init_activation.png |
| G-CHECK | Week 6 gate | PARTIAL | docs/checks/week06.txt (17 NN tests pass; MLP 3 seeds; re-run refused by ledger; 228 passed overall) and cumulative_week06.txt all pass; waits for owner's two Explain-Backs ≥ 4/5 and tag |
| H0 | DeepLog design on paper (delegated by owner) | DONE (Explain-Back pending) | docs/LSTM.md §1: design table, three failure modes (failure mode 2 later confirmed by the test errors) |
| H1 | Sequence (window) dataset | DONE | app/ml/nn/lstm.py; tests/test_windows.py (14 tests); one left-padded window per event; 7,090,861 normal training windows → 32,996 unique at h = 10 |
| H2 | Train the LSTM (L0, delegated by owner) | DONE (Explain-Back pending) | ml/training/train_lstm.py; val next-key acc 0.939 vs bigram 0.714 and most-frequent 0.163; 9.2–9.5 s/epoch CPU; curves docs/figures/HDFS_lstm_training_curves.png; CRITIC training review triaged |
| H3 | Top-g detector, tuning on validation, error analysis | DONE | ml/training/eval_detector.py; h = 10, g = 9, k = 1 (g swept 1..20); tests/test_detector.py (6 TESTER tests + 1 strict xfail for the truncated-session limit); 10-session error analysis in docs/LSTM.md §2.7 |
| H4 | Seeds, timing, model card | DONE | 3 seeds test F1 0.714 (0.702–0.732); throughput 597–630 sessions/s single, 12,134–16,137 batched; docs/LSTM.md model card with 6 limits; val→test gap diagnosed (ml/training/lstm_gap_analysis.py); CRITIC honesty review triaged |
| H-CHECK | Week 7 gate | PARTIAL | docs/checks/week07.txt and cumulative_week07.txt; waits for owner's H2 Explain-Back ≥ 4/5 and tag |
| I0 | One evaluation harness, final comparison | DONE | ml/evaluate.py (`--final` re-reads frozen test scores of 12 models, same metrics + bootstrap CIs, first/second-half F1, paired bootstrap); tests/test_evaluate.py; table in docs/BASELINES.md "Week 8 final"; CRITIC audit docs/agents/reviews/week08_i0_critic_evaluation.md triaged |
| I1 | Score fusion | DONE | ml/training/fuse_scores.py (OR, max, weighted w∈{0.25,0.5,0.75} on validation-CDF-normalised scores; rule and cut-off chosen on validation); tests/test_fusion.py; docs/FUSION.md: LR+LSTM 0.973 < LR 0.995 on test → serve LR alone, LSTM kept as evidence |
| I2 | Versioned artefacts, inference in the worker | DONE | ml/training/export_models.py (sha256 + library versions in meta.json); app/ml/serving.py, app/ml/registry.py, app/workers/scoring.py; tests/test_serving.py S01–S15 (hash mismatch, sklearn version guard, rescore, preload); docs/SECURITY.md "Model artefacts (I2)" |
| I3 | End-to-end run and performance | DONE | scripts/e2e_hdfs_slice.py --lines 500000: 6/6 checks true, parity 14,765 blocks 0 mismatches, 251 TP / 0 FP / 1 FN; scripts/perf_report.py; docs/PERFORMANCE.md I3 (bottleneck = scoring, 1,218 lines/s; preload fix 171 → 1,687 lines/s); TESTER perf plan docs/agents/reviews/week08_i3_tester_perf.md (triaged in PERFORMANCE.md); repeat run at the gate check: 1,177 s, score 766 lines/s on a busier laptop, identical results |
| I4 | Audit 2 and go/no-go | DONE (criterion 5 = owner's Explain-Back, pending) | docs/agents/audits/audit2_{critic,tester,atlas}.md (local models, verbatim); docs/GATE_W8.md: decision GO |
| I-CHECK | Week 8 gate | PARTIAL (owner's Explain-Back pending) | docs/checks/week08.txt: pytest 252 passed / 1 skipped / 8 xfailed, `evaluate.py --final` (ledger OK, 12 models each evaluated once), e2e 500k re-run 6/6 checks true with identical results, perf_report; docs/checks/cumulative_week08.txt: lint, 252 tests, migrations at head, data checksums, parser, counts (500,000 = 500,000, 0 duplicates), ledger all OK |
| J0 | Tokenisation on real log lines (L0, delegated by owner) | DONE (Explain-Back pending) | scripts/tokenise_lines.py → reports/llm/tokenisation.{json,md}; docs/LLM_NOTES.md §1 (block IDs, IPs and numbers split into many tokens; prediction rule written down); tests/test_tokens.py |
| J1 | Embeddings and attention by hand (L0, delegated by owner) | DONE (Explain-Back pending) | app/ml/attention.py; tests/test_attention.py (12 TESTER tests: shapes, rows sum to 1, causal mask, scaling, stability, matches torch scaled_dot_product_attention); scripts/embed_similarity.py → reports/llm/embeddings_similarity.json; LLM_NOTES.md §2-3; TESTER review docs/agents/reviews/week09_j1_tester_attention.md triaged |
| J2 | Four models via Ollama + LiteLLM, client and config | DONE | configs/models.yaml, app/llm/config.py, app/llm/client.py (retries, timeout, one llm_calls row per call incl. errors, migration 0006, context-overflow guard L13); tests/test_llm_client.py (13, mocked); scripts/llm_smoke.py: 4/4 roles OK + Ollama-down check → LLMUnavailable after 9.5 s; docs/MODELS.md (licences read with `ollama show --license`) |
| J3 | Latency, memory, structured-output reliability | DONE | scripts/llm_bench.py; docs/LLM_BENCH.md (gate run 4, Docker stopped; docs/checks/week09.txt): every role 100% schema-valid after ≤ 2 retries [89%, 100%], max p95 35.8 s (detective), pipeline 91-104 s per tiny incident; run 1 discarded (prompt cache), run 2 discarded (Ollama stall), run 3 kept for comparison; pipeline keep_alive experiment reports/llm/pipeline_*.json; TESTER + CRITIC reviews triaged in LLM_BENCH.md |
| J4 | Context window and sampling experiments (L0, delegated by owner) | DONE (Explain-Back pending) | scripts/llm_context_experiments.py → reports/llm/context_experiments.json; LLM_NOTES.md §4-5: needle 60/60 up to 9,536 tokens, silent truncation at num_ctx 2048 (start cut), temperature sweep 0/0.2/0.8 → 0/2/5 answers changed; bundle limit 40 lines / 1,500 tokens |
| J-CHECK | Week 9 gate | PARTIAL (owner's two Explain-Backs and ATLAS check pending) | docs/checks/week09.txt: attention + client tests pass, smoke 4/4, bench complete (all roles ≥ 90%), `ollama ps`; decisions recorded below (model set, bundle size, keep_alive) |
| K0 | Schemas and incident taxonomy | DONE | app/schemas.py (ScoutOutput, closed 8-category Literal, line-id lists, extra fields forbidden); tests/test_schemas.py (13, incl. DETECTIVE, JUDGE and report schemas for later weeks); docs/TAXONOMY.md (8 categories, tie-break rules, 8 planned faults → 8 categories); CRITIC review docs/agents/reviews/week10_k0_critic_taxonomy.md triaged (finding 4 → Week 11 item) |
| K1 | Deterministic incidents and evidence bundles | DONE | app/incidents/bundle.py; tests/test_bundle.py (15: byte-identical output, 1,500-token budget on a 10,000-line incident, rarest line kept, redaction + IP pseudonyms, contiguous line ids, real HDFS blocks); scripts/build_triage_benchmark.py: 223 bundles, max 1,498 tokens / 16 lines; TESTER review week10_k1_tester_bundle.md triaged in SCOUT.md §5 |
| K2 | SCOUT triage agent | DONE | app/llm/scout.py, app/llm/prompts/scout*.{md,txt} + 3 dev few-shot examples; tests/test_scout.py (13 tests: mocked scenarios incl. fallback, invalid ids, injection guard, held-out refusal, report naming); smoke 20/20 schema-valid |
| K3 | Labelled triage benchmark | DONE | benchmark/triage/labels.csv: 223 bundles (163 BGL, 60 HDFS; dev 113 / held-out 110), silver labels from BGL tags + HDFS labels; docs/LABELLING_GUIDE.md; agreement with a second labeller (qwen3:8b, guide only) 76.7%, Cohen's kappa 0.708 (benchmark/triage/agreement.md) |
| K4 | Evaluate SCOUT, harden the input path | DONE (held-out below goal, disclosed) | docs/SCOUT.md: dev v1 0.521 → v2 0.700 (chosen) → v3 0.691; held-out once: macro-F1 0.650 [0.461, 0.743], accuracy 0.578 [0.477, 0.670], 100% schema-valid; injection 6/10 → 10/10 with guard; red team: critic set 10/10, evasion set 5 → 7/10 (guard v1.1), 0 false positives on 15.9 M real lines (docs/SECURITY.md); tests/test_injection.py |
| K-CHECK | Week 10 gate | PARTIAL (owner's ATLAS check pending) | docs/checks/week10.txt: schema/bundle/SCOUT/injection tests 54 passed (10 skipped need a live model), dev eval re-run 0.698 vs 0.700 (110/111 answers identical; the 1 change is the K4 guard rule, docs/SCOUT.md), held-out `--final` refuses a second run (exit 2); largest SCOUT prompt 3,175 tokens < 3,896 room; ≥ 120 labelled bundles with kappa; intervals reported |
| L0 | Runbook corpus | DONE (owner's source reading pending) | runbooks/*.md: 42 chunks (34 fault, 8 distractors), 80-158 words, 4 sections, own words; all 42 source URLs HTTP 200 on 2026-12-14; tests/test_retrieval_metrics.py corpus checks incl. destructive-wording guard; CRITIC review (2 parts, qwen3:8b) triaged in docs/RAG.md §1 (10 findings, none accepted, reasons given) |
| L1 | Embed, store and search with pgvector | DONE | migration 0007 (runbook_chunks, vector(768), HNSW cosine), app/rag/{corpus,embed,store}.py, scripts/ingest_runbooks.py (sha256 incremental; 3/3 sanity queries); GET /v1/runbooks/search tested in tests/test_rag_store.py and live in Docker (api → Ollama on the host) |
| L2 | Retrieval evaluation against a baseline | DONE | benchmark/retrieval/queries.csv (dev 25 / held-out 25, incl. 10 no-answer); dev: TF-IDF / embedding / hybrid recall@5 0.933 / 0.983 / 1.000; hybrid chosen by the predeclared rule; held-out once: recall@5 0.942, MRR 1.000, cut-off accuracy 0.960 (cut-off 0.4328, k 3, configs/retrieval.yaml); second held-out run refused |
| L3 | DETECTIVE root-cause agent | DONE | app/llm/detective.py, prompts/detective*.{md,txt}, app/llm/citations.py; tests/test_detective.py + tests/test_citation_checker.py; dev 20 BGL bundles: schema-valid 20/20, citation-valid 20/20 [0.84, 1.00], median 48.7 s; 5 HDFS: 5/5; 5 hallucination patterns in docs/RAG.md §4 |
| L4 | (OPT) Similar past incidents | DONE (code; measurement in Week 13) | app/rag/memory.py, migration 0008 (incident_memory, confirmed causes only), tests/test_memory.py; off by default; the keep/drop decision needs incidents with confirmed causes → ablation on Week 13 dev fault incidents |
| L-CHECK | Week 11 gate | PARTIAL (owner's source reading and ATLAS check pending) | docs/checks/week11.txt |
| M0 | JUDGE verifier | DONE | app/llm/judge.py, prompts/judge*.{md,txt}: one call per claim, only the cited lines, verdict supported/partial/unsupported + reason; no valid verdict → unsupported; deterministic aggregation; tests/test_judge.py |
| M1 | SCRIBE and the fact checker | DONE (SCRIBE off at runtime after M4) | app/llm/scribe.py, app/llm/factcheck.py (numbers, timestamps, quoted tokens must be in the input; dotted dates fixed at the gate, test f7); 5 sections, ≤ 250 words, 1 retry, else a code-built report; title and severity by code; tests/test_scribe.py |
| M2 | Orchestrator state machine | DONE | app/orchestrator/{machine,jobs}.py, migration 0009 (incidents, incident_events, llm_calls.incident_id); analysis RQ queue + claim + sweeper; tests/test_orchestrator.py O01-O19 (fallbacks, deadline, illegal transition, DB trace, Ollama down, SCRIBE switch); docs/ORCHESTRATOR.md |
| M3 | Fabrication benchmark and injection suite | DONE | benchmark/judge (60 items, sha-pinned): gemma3:4b detection 21/30 = 0.70 [0.52, 0.83], false reject 0/30 [0.00, 0.11]; same family qwen3:4b 0.67 [0.49, 0.81] (within noise); live injection suite 30 passed (10 logs through the whole pipeline); CRITIC review triaged in docs/GATE_W12.md |
| M4 | Audit 3 and the kill criterion | DONE | 30 end-to-end runs (reports/e2e/run30.*): SCOUT 30/30, DETECTIVE 30/30, JUDGE 55/55, SCRIBE 16/29 = 0.55 [0.38, 0.72] → SCRIBE off at runtime, report built by code (docs/GATE_W12.md); confirmation run of the shipped three-role pipeline (reports/e2e/run30_scribe_off.*): 30/30 DONE, all roles 30/30, 30/30, 58/58, median 86.5 s; Audit 3 (qwen3:8b) triaged there |
| M-CHECK | Week 12 gate | PARTIAL (owner's ATLAS check pending) | docs/checks/week12.txt |
| N0 | Demo system to break | DONE | demo/ (shop app + Postgres + Redis + pricing service + toxiproxy + load generator, compose project lsdemo); demo/shipper.py ships app.log to the ingest API: 72,804 healthy lines in 146 batches, replay after deleting the offset → still 146 batches / 72,804 events, verify_counts OK (docs/BENCHMARK.md §1, §4) |
| N1 | Eight fault injectors with ground truth | DONE | demo/faults.py (8 faults, each with cleanup, category and expected cause; keyword rubric written before any run); tests/test_faults_rubric.py; every injector run once by hand (docs/checks/week13_handtest.txt); CRITIC validity review triaged in BENCHMARK.md §2 |
| N2 | Collect 40 incidents, fixed protocol and split | DONE | benchmark/run_all.py (8 faults × 5 runs, shuffled, resumable), benchmark/SPLIT.md (dev runs 1-2 / test runs 3-5, written before the first run), data/benchmark/SHA256SUMS (82 files, all OK); every injector's effect checked in the logs; benchmark/detect.py + app/ml/window_detector.py: 40/40 detected, 0/464 healthy windows flagged [0, 0.82%], time to detection median 17.7 s; TESTER protocol review triaged |
| N3 | End-to-end evaluation and ablations | DONE (owner's re-check of the manual decisions pending) | benchmark/score.py, ablate.py; test run once: top-1 9/24 = 0.38 [0.21, 0.57], top-3 16/24 = 0.67 [0.47, 0.82], category 5/24; no retrieval 13/24 / 15/24 (McNemar p = 0.125, inside the noise); no JUDGE identical; benchmark/manual_check.csv 342 rows checked (41 overrides with reasons, κ 0.76 vs the rubric); reports/benchmark/results.{md,json}; CRITIC results review triaged in BENCHMARK.md §5 |
| N4 | Error analysis (L0, done by the assistant, disclosed) | DONE (owner must redo the judgement calls) | docs/ERROR_ANALYSIS.md: all 15 test top-1 misses, first failing stage (retrieval 9, detection/harness 4, hypothesis 2), insight, 2 fixes chosen and not applied (post-hoc simulation in benchmark/diagnose_retrieval.py → reports/benchmark/retrieval_diagnosis.txt) |
| N-CHECK | Week 13 gate | PARTIAL (owner's ATLAS check and tag pending) | docs/checks/week13.txt: demo stack up, run_all skips all 40 done units, second `--final` refused (exit 2) for both test configurations, ablate + report regenerated, 82/82 checksums OK, manual CSV complete, 21 benchmark tests pass, ruff clean; docs/checks/cumulative_week13.txt |
| O0 | Finish the read API | DONE | app/api/incidents.py: `GET /v1/incidents` (status/category/since/until filters, opaque cursor pages, newest first), `GET /v1/incidents/{id}` (evidence lines, hypotheses with JUDGE verdicts, report; no raw replies or key hashes), `POST /v1/incidents/{id}/feedback`, `GET /v1/models`; docs/API.md + docs/openapi.json regenerated; tests/test_incidents_api.py |
| O1 | Minimal interface | DONE | app/web/ (Jinja2, autoescape on, no JavaScript, CSP `script-src 'none'`, signed HttpOnly SameSite=Strict session cookie, CSRF on every form); list, detail, login pages; script-tag test `test_ui_escapes_log_lines_and_model_output`; fallback banner shown for an incident analysed with Ollama unreachable (docs/checks/week14.txt); CRITIC UI review triaged in docs/USABILITY.md §6 |
| O2 | Feedback loop | DONE | migration 0010 `feedback` table (one row per incident × hypothesis × key, re-answer updates and resets the review); scripts/review_feedback.py (owner review), scripts/export_feedback.py (only reviewed rows, no key ids, deterministic); policy in docs/FEEDBACK.md; tests/test_feedback_export.py; TESTER reviews triaged |
| O3 | Usability test with three people (L0) | PARTIAL (the three sessions are an owner action) | docs/USABILITY.md: protocol with success criteria fixed before any session; heuristic review by the assistant (disclosed, not a substitute); two cheapest problems fixed and tested (`partial only` badge, note-before-buttons + one-line meaning of supported/partial) |
| O-CHECK | Week 14 gate | PARTIAL (owner's sessions, ATLAS check and tag pending) | docs/checks/week14.txt (fresh stack at 0010): 501 tests pass; `/v1/incidents?limit=5` pages; 401 without a key; UI login → list (24 replayed test incidents) → detail; CSP/X-Frame-Options headers; fallback banner with Ollama unreachable; feedback via API and UI (403 without CSRF); export 0 rows before review, 1 after; ruff clean; docs/checks/cumulative_week14.txt |

| P0 | Load test (20 users, 5 min) | DONE | docs/PERFORMANCE.md "Ingest under concurrent load": before (1 API process) p95 660 ms; causes found by profiling (one process; per-row executemany insert) and fixed (4 API processes, one `unnest` insert per batch, cheaper redaction with identical output); 7 runs after the fix (2 host, 5 in-network) all meet the targets: 2,508 lines/s offered and accepted, p95 148-190 ms (median 178 host / 172 network), 0 errors, 0 lost lines; reports/perf/; TESTER review triaged (docs/agents/reviews/week15_p0_tester_load.md) |
| P1 | Chaos tests | DONE | docs/RELIABILITY.md "Platform chaos tests": Redis down 60 s, Postgres restarted twice, Ollama cut inside DETECTIVE, worker killed inside DETECTIVE, Postgres volume full, plus the CRITIC's top three (slow Redis, Redis full, clock jumps): 0 accepted lines lost and 0 duplicates in every run, no manual step except freeing the disk; four defects found and fixed with tests (Redis breaker, DB 503 + Retry-After, live-detection bind-parameter stall, fencing after a clock-jump reclaim); reports/reliability/ |
| P2 | Security review | DONE | docs/SECURITY.md threat model + OWASP LLM Top 10 2026 mapping + web checklist; pip-audit 0 known vulnerabilities after upgrades (reports/security/); CRITIC threat review triaged (10 conditional findings checked; cookie-flag, header and logout-CSRF tests added and mutation-checked); own finding fixed: per-source cap on waiting incidents; injection suites: deterministic 122 passed, with the real models (RUN_LLM_TESTS=1) 61 passed, 0 skipped (88 min) |
| P3 | One-command reproducibility | DONE | `ml/reproduce.py` (make reproduce): checksums (tamper copy → exit 2, reports/reproduce/tamper_check.txt), environment + commit recorded, rebuild identical (10 files, content), 10 final models retrained from frozen configs/seeds; two consecutive runs REPRODUCED, every F1 equal to the ledger, largest difference 0.0 (556 s / 559 s CPU); requirements-lock.txt; reports/mlflow_runs.json (45 runs); docs/REPRODUCE.md; fixed on the way: build timestamp in meta.json, absolute paths in the log |
| P4 | Coverage, flaky tests, cleanup | DONE | coverage 94% → 96% (4,332 statements, 158 missed; reports/coverage/week15.txt); new tests for the incident sweeper, worker entry point, detection thread, embeddings, enqueue failure, session expiry/revocation; 15 deliberate bugs inserted, each caught; full suite 5× in a row twice with 0 failures (552 passed, 21 skipped, 8 xfailed); ruff clean, no TODOs, every module has a docstring; CRITIC test-quality review triaged and its 3 bugs caught (docs/TESTING.md) |
| P-CHECK | Week 15 gate | PARTIAL (owner's ATLAS check and week15-done tag pending) | docs/checks/week15.txt: make reproduce twice → REPRODUCED, largest F1 difference 0.0; the masterbook Locust command → 2,507.8 lines/s, p95 187.9 ms, 0 errors, 0 lost (742,500 accepted = stored = processed); pip-audit → 1 new pillow advisory with no fix released, accepted (dev-only, absent from the images; docs/SECURITY.md); pytest --cov → 554 passed, 96%; LLM injection suites 61 passed; docs/checks/cumulative_week15.txt (LLM smoke 4/4 OK, e2e 3/3 DONE, benchmark tables unchanged, reproduce OK) |
## Current week
Weeks 0-11 done on the code side (merged). Week 12 (M: JUDGE, SCRIBE, orchestrator, kill criterion) done on the code side on 2026-12-14: SCRIBE failed the kill criterion and is off at runtime (three LLM roles). Owner items open: A5 self-diagnostic, all Explain-Backs and MENTOR quizzes, ATLAS weekly checks, opening the 42 runbook sources, weekNN-done tags. Week 13 (N: demo stack, 8 fault injectors, 40 incidents, end-to-end evaluation, error analysis) done on 2026-12-22: held-out top-1 0.38, top-3 0.67, retrieval and JUDGE show no measurable benefit on this benchmark (docs/BENCHMARK.md §5, docs/ERROR_ANALYSIS.md). Week 14 (O: read API, web interface, feedback loop) done on the code side on 2026-12-22; the three usability sessions are an owner action. Week 15 (P: load, chaos, security, reproducibility, coverage) done on 2026-12-22: all load targets met after two fixes, 0 accepted lines lost in every chaos scenario, four defects fixed with tests, make reproduce exact on two runs, coverage 96%. Next: Week 16 (Q) release.

## Key measured numbers (update as they appear)
- HDFS lines: 11,175,629 verified (A3); 575,061 blocks, 2.93% anomalous
- BGL lines: 4,747,963 verified (A3); 7.34% alert lines; 47,479 windows of 100, 10.11% anomalous
- HDFS split anomaly rates: train 3.23%, val 3.48%, test 1.46% (random-guess test PR-AUC 0.0146)
- BGL UNK share after the train cut: val 43.7%, test 77.0% of events (heavy template drift)
- Chaos (E3): 0 lost, 0 duplicates in worker-kill and Redis-restart runs of 50,000 lines
- llama3.2:3b on CPU: 14.6 tokens/s generation, 115 tokens/s prompt, 2.6 GB loaded (A2)
- 16 GB model set smoke test (docs/HARDWARE.md): gen tok/s llama3.2:3b 14.8, phi4-mini 12.8, qwen3:4b 11.4, gemma3:4b 11.2, qwen3:8b 6.0 (5.95 GB); all returned valid JSON; nomic-embed-text 768 dims
- Parser grouping accuracy HDFS 2k: own = 0.9975, drain3 = 0.9975 (16 vs 14 templates); BGL 2k: own = 0.9685, drain3 = 0.9685 (105 vs 120)
- drain3 throughput on 100,000 raw lines: HDFS 23,774 lines/s, BGL 17,053 lines/s
- Best baseline test F1 (95% CI), HDFS: logistic regression 0.995 [0.993, 0.997], PR-AUC 0.996; RF 0.977, PCA 0.872, IF 0.175; random-guess PR-AUC 0.0146
- HDFS has only 519 distinct train count vectors; 99.9% of test sessions repeat a train pattern; on the 115 novel test sessions LR F1 0.88, RF 0.50
- MLP (G3) test F1 mean 0.9953 (seeds 0.9952–0.9955), PR-AUC 0.9997; same 14 misses as LR
- LSTM (H4) test F1 mean 0.714 (seeds 0.702–0.732), PR-AUC 0.688; validation F1 0.904. 463 of 466 test misses are 2-event truncated sessions (all anomalous; invisible without an end-of-session token); FP rate 0.14% → 0.37% with a 2.6x rise of a rare normal ordering
- LSTM CPU throughput: 597–630 sessions/s one at a time, 12,134–16,137 sessions/s batched; 62,733 parameters
- End to end (I3), 500,000 HDFS lines, one worker: 820 s; ingest 7,851 lines/s (p95 ack 131 ms), parse job 1,554 lines/s, score job 1,218 lines/s; worker peak 362 MiB; online = offline scores on 14,765 complete blocks; 251 TP / 0 FP / 1 FN. Repeat run at the Week 8 gate check (2026-12-08, laptop under load): 1,177 s, ingest 5,343 lines/s (p95 148 ms), score job 766 lines/s, identical results (docs/PERFORMANCE.md "Two runs of the same check")
- Schema-valid rate per LLM role (J3, 30 prompts × 2 temperatures, after ≤ 2 retries): scout 100%, detective 100%, judge 100%, scribe 100% (each [89%, 100%] Wilson); first try also 100%
- LLM latency per call on tiny prompts (J3 gate run 4, Docker stopped): median scout 7.2 s, detective 33.2 s, judge 20.1 s, scribe 17.9 s; p95 max 35.8 s; run 3 gave 8.5 / 39.9 / 15.9 / 9.5 s (run-to-run variation up to 1.9x for scribe); one incident through all four roles 1.5-1.75 min (86-104 s); RAM loaded: scout 2.6 GB, detective 6.7 GB, judge 3.1 GB, scribe 3.7 GB
- Context (J4): needle found 60/60 up to 9,536 tokens; silent start-truncation when the prompt exceeds num_ctx; 9,500 tokens ≈ 3 min per call
- Triage benchmark (K3): 223 bundles, kappa 0.708 with a second (LLM) labeller
- SCOUT (K4): dev macro-F1 0.700 [0.541, 0.802] (prompt v2); held-out macro-F1 0.650 [0.461, 0.743], accuracy 0.578 [0.477, 0.670], schema-valid 100%, median 8.2 s per bundle
- Injection (K4): 10/10 base cases resisted with the guard (6/10 without); red-team evasion set 7/10; guard false positives 0 of 15.9 M real lines
- Runbook retrieval (L2), held-out once, hybrid: recall@5 0.942, MRR 1.000, cut-off accuracy 0.960 (TF-IDF 0.917 / 0.975 / 0.960; embedding 0.892 / 0.925 / 0.920)
- DETECTIVE (L3) dev: schema- and citation-valid 20/20 BGL [0.84, 1.00] and 5/5 HDFS on the first attempt; median 48.7 s (BGL), 89.4 s (HDFS); 0/20 BGL bundles had a runbook above the cut-off (corpus targets the demo stack)
- JUDGE (M3) fabrication benchmark, gemma3:4b: detection 21/30 = 0.70 [0.52, 0.83], false reject 0/30 [0.00, 0.11], exact label 48/60, median 15.2 s per claim; weak on changed numbers (2/6) and irrelevant lines (3/6); same family qwen3:4b 20/30 = 0.67 [0.49, 0.81] (within noise)
- End to end (M4), 30 dev incidents, four roles: valid SCOUT 30/30, DETECTIVE 30/30, JUDGE 55/55, SCRIBE 16/29 = 0.55 [0.38, 0.72]; 29 DONE + 1 FALLBACK (laptop standby); median 162 s, p90 385 s per incident (SCRIBE ≈ 50 s of it)
- RCA top-1 / top-3 on 24 test incidents (N3, manual check, Wilson CI): 9/24 = 0.38 [0.21, 0.57] / 16/24 = 0.67 [0.47, 0.82]; category 5/24 = 0.21; dev 8/16 / 12/16; median 146 s, p90 178 s per incident (CPU)
- Ablations on test: no runbook retrieval 13/24 / 15/24 (4 discordant pairs all one way, McNemar p = 0.125, inside the noise); no JUDGE identical to full on all 40 incidents; dev memory +2 top-1 (p = 0.5)
- Demo detection (N2): 40/40 faults, 0/464 healthy windows flagged (Wilson [0, 0.82%] per window, 3.9 h), time to detection median 17.7 s (1.0–37.4 s)
- Ingest throughput, p95 ack latency: 4,888 lines/s single client, p95 71 ms (C1 baseline, docs/PERFORMANCE.md)
- Test coverage: 92% (Week 1), 96% (Week 2, 62 tests), 94% (Week 3, 79 passed + 20 skipped student-parser tests)
- Ingest under 20 concurrent clients (P0, Week 15): before 1 process p95 660 ms; after 4 processes + bulk insert 2,508 lines/s, p95 148-190 ms over 7 runs (median 172 ms network / 178 ms host), 0 errors, 0 lost; processing ~1,250 lines/s (drain 285-320 s after 5 min of load)
- Chaos (P1, Week 15): 0 accepted lines lost and 0 duplicates in Redis down (400k lines), Redis slow / full (200k each), Postgres restart (200k), Postgres disk full (100k); Ollama cut → fallback in ~10 s; worker killed → reclaimed after 1,810 s, then DONE
- Reproduction (P3): 2 runs, 10 models, largest F1 difference 0.0; 556 s and 559 s on CPU
- Test coverage (P4, Week 15): 96% of app/ (552 passed, 21 skipped, 8 xfailed), 15 inserted bugs caught

## Decisions (date, decision, reason)
- 2026-12-05: Hardware is 16 GB RAM, CPU-only (i7-13700H, Intel Iris Xe) → 16 GB model set (Part 4), CPU inference.
- 2026-12-05: No paid API keys anywhere in the project (owner's constraint); all runtime LLMs local via Ollama.
- 2026-12-06: Owner asked to finish Weeks 1–3 in one go; Claude Code writes L1/L2 code (owner's explicit override of "before your own attempt"), L0 tasks (C2, D0, D1) stay student-written. Owner must Explain-Back every L1/L2 file.
- 2026-12-06: Postgres image pinned to pgvector/pgvector:0.8.7-pg19-trixie (README tag pg19-trixie); volume mounted at /var/lib/postgresql (Postgres 18+ layout).
- 2026-12-06: Alembic scripts live in migrations/ (not alembic/) so the folder never shadows the alembic package.
- 2026-12-06: Local URLs use 127.0.0.1, not localhost: on this Windows/Docker setup localhost tries ::1 first and the connection hangs; engines also get connect_timeout.
- 2026-12-06: Ingest status codes: 413 for body > 2 MB (transport level), 422 for > 1,000 events / line > 8 KB / naive or future timestamps (field validation), 400 for undecodable bodies, 409 for a reused key with a different payload. Idempotency via ingest_batches(source_id, idempotency_key) plus a per-event key '<batch key>:<position>'.
- 2026-12-06: Rate limiter fails OPEN when Redis is down (RATE_LIMIT_FAIL_OPEN=true): losing logs during an incident is worse than briefly unthrottled authenticated clients.
- 2026-12-06: C2 stays the student's (L0); the masterbook allows moving C2/C3 to the Week 4 buffer in this holiday week → C2 deadline: Week 4 buffer.
- 2026-12-06: PARSER default = drain3 until the student's SimpleDrain exists; revisit after D2 (masterbook: if own is far below drain3, keep drain3 as pipeline default and own as learning artefact).
- 2026-12-06: Template IDs = templates.id keyed by (parser, cluster_id); text updated in place as clusters generalise; parser snapshots in parser_state via checkpoint(). Both parsers use the same masks (app/ml/masking.py) for a fair comparison.
- 2026-12-06: Parser tests use generated HDFS-shaped lines so CI needs no LogHub data (raw logs are never committed).
- 2026-12-06: CI tests Python 3.11 (Docker image) and 3.12 (laptop) for compatibility; DB tests fail (not skip) in CI when Postgres is missing.

- 2026-12-06: Owner delegated the L0 tasks (C2, D0, D1 and all "deliberately not written" items) to Claude and asked to finish through Week 7. Owner still does Explain-Backs, quizzes and tags.
- 2026-12-06: PARSER stays drain3 for the pipeline: own SimpleDrain matches its accuracy on both 2k samples but drain3 is the maintained library; own parser kept as learning artefact and alternative.
- 2026-12-06: Queue = RQ 3.0.1 on Redis with at-least-once delivery + idempotent job (advisory lock, processed_at check); sweeper requeues unprocessed batches; stale-heartbeat 90 s and overdue-schedule 120 s detection (RQ's own maintenance is 600 s); Redis AOF everysec.
- 2026-12-06: Fork safety: the SQLAlchemy pool is discarded in forked RQ work horses (os.register_at_fork); without it, prepared statements collided (DuplicatePreparedStatement).
- 2026-12-06: BGL lines with an empty message (34,470) are kept as events, not dropped, so window boundaries match the file.
- 2026-12-06: HDFS is the primary dataset for Weeks 5–7; BGL results carry the drift caveat (77% UNK test events).
- 2026-12-06: drain3 0.9.11 pins cachetools==4.2.1 while mlflow-skinny needs cachetools>=5: MLflow lives in its own extra ([tracking]) and CI installs it in a separate pip step; pip check warns, both work.
- 2026-12-06: ML code lives in app/ml (evaluate.py, tracking.py, nn/); training scripts in ml/training/. Test ledger reports/baselines/test_ledger.jsonl enforces one final test evaluation per (dataset, model).
- 2026-12-06: Local development agents: gemma3:4b loops at temperature 0 ("token repeat limit reached"); it runs at temperature 0.2, seed 0, repeat_penalty 1.15.
- 2026-12-06: HDFS baseline result is reported as two numbers: F1 0.995 on all test sessions and 0.88 on the 115 test sessions whose count vector never occurs in training (leakage_checks.py); the second is the honest estimate for new failure types.
- 2026-12-06: Week 5 baselines on HDFS only; BGL count-vector baselines skipped (77% UNK test events).
- 2026-12-06: LSTM training samples windows in proportion to their count (100 steps of 1,024 per epoch) instead of one weighted pass over unique windows (5 steps per epoch; stopped at accuracy 0.35). g swept 1..20 so the optimum is inside the grid.
- 2026-12-06: The LSTM's test F1 (0.714) is reported as measured and not re-tuned; the end-of-session-token fix becomes a new model name (lstm_eos) with its own single test evaluation if it is built (Week 8 or later). Fusion in Week 8 can cover truncated sessions because PCA and the supervised models catch all of them.
- 2026-12-07: Fusion (I1): no rule beat logistic regression; LR alone is the served decision model and the LSTM is stored as a second score (evidence for incident bundles), not part of the decision (docs/FUSION.md).
- 2026-12-07: Model artefacts are loaded only after their sha256 matches the registry row and their recorded scikit-learn version matches the installed one (pickles are code; docs/SECURITY.md). The worker image moved to Python 3.12 so numpy 2.5.5 / scikit-learn 1.9.1 / torch 2.15.0 (CPU) match the laptop exactly; CI keeps 3.11 as the minimum supported version.
- 2026-12-07: The worker parent preloads active models before forking each job (RQ forks a work horse per job, which threw away the in-process cache): scoring 171 → 1,687 lines/s on 5,000 lines.
- 2026-12-07: Remaining bottleneck (scoring, 1,218 lines/s on 500,000 lines) is left for Week 15: executemany upsert, stored template column, score idle sessions instead of every touched session.
- 2026-12-08: Week 8 gate decision GO to the LLM phase (docs/GATE_W8.md); criterion 5 (Explain-Back) is the owner's and pending. Week 15 benchmarks use 5 runs per configuration and record free memory, because two runs of the same 500k check differed 1.5x in speed on this laptop (identical results).
- 2026-12-08: Committed logs and docs carry no absolute user paths (check outputs are rewritten to repo-relative paths; the data folder is written as %USERPROFILE%\LogSentinelData).
- 2026-12-08: Week 9 model set kept as installed: SCOUT llama3.2:3b, DETECTIVE qwen3:8b (think off), JUDGE gemma3:4b, SCRIBE phi4-mini; no role rejected by the J3 rules (schema-valid ≥ 90%, p95 within limit) (docs/LLM_BENCH.md, docs/MODELS.md).
- 2026-12-08: Every LLM call goes through app/llm/client.py: JSON schema, ≤ 2 retries, timeout, per-call log row (llm_calls, migration 0006), and a context guard that refuses prompts that cannot fit num_ctx, because Ollama silently cuts the start of an over-long prompt (J4, docs/LLM_NOTES.md).
- 2026-12-08: Evidence bundles are capped at 40 lines and 1,500 tokens (J0/J4 measurements: speed falls with prompt length; 9,500 tokens ≈ 3 min per call on this laptop).
- 2026-12-09: Benchmark protocol: Docker stopped, one warm-up call per role, temperature 0 and the role temperature, seed fixed, free RAM and `ollama ps` recorded; a run disturbed by another load or a stalled call is re-measured, not averaged in (runs 1, 2, a stalled SCRIBE pass in run 4 and a run-4 attempt during which Docker Desktop started itself are kept as evidence only; the script now records Docker at every memory check).
- 2026-12-09: keep_alive: SCOUT 10m (runs on every incident); DETECTIVE, JUDGE, SCRIBE 0 (unload after use). Keeping JUDGE/SCRIBE loaded pushed DETECTIVE into paging: pipeline 104-274 s → 86-95 s per incident (reports/llm/pipeline_*.json).
- 2026-12-09: Triage labels: silver labels from BGL alert tags and HDFS block labels, mapped by docs/LABELLING_GUIDE.md; review 2 (before any held-out run) moved the node-map errors to `configuration`. The second labeller is an LLM (qwen3:8b with the guide only) because there is no second person; kappa 0.708 is reported with that caveat.
- 2026-12-09: SCOUT prompt v2 chosen on dev (v1 0.521, v2 0.700, v3 0.691); held-out evaluated once with v2 (macro-F1 0.650), and `eval_scout.py --split heldout --final` refuses a second run (test K12).
- 2026-12-14: Runbooks live in the tracked folder runbooks/ (not data/runbooks/, which .gitignore hides). Retrieval = hybrid 0.5·embedding + 0.5·TF-IDF, cut-off 0.4328, k = 3, chosen on dev by a rule fixed before evaluation; the corpus is frozen after the held-out run (CRITIC wording changes declined, docs/RAG.md).
- 2026-12-14: DETECTIVE's reply schema follows the masterbook prompt (cause, cited lines, runbook ids, confidence); ids H1-H3 are assigned by code and the category comes from SCOUT. JUDGE and SCRIBE schemas were revised in the same contract change (verdicts supported/partial/unsupported; Markdown report + code-built ticket fields).
- 2026-12-14: The API container reaches Ollama on the host through host.docker.internal (OLLAMA_API_BASE_DOCKER overrides); Ollama is not containerised (model size, CPU).
- 2026-12-14: Week 12 kill criterion: SCRIBE 16/29 valid [0.38, 0.72] (0.86 at the most lenient reading) → SCRIBE is not called at runtime; the REPORT step builds the report by code from the verified facts (`Deps.use_scribe` / `SCRIBE_ENABLED`, default off). Only the failing role is dropped because the M4 rule is per role and JUDGE passes (55/55). Disclosed in README and docs/GATE_W12.md.
- 2026-12-14: JUDGE stays gemma3:4b (different family from DETECTIVE): the same-family comparison is within the noise, so the Part 4 assumption is neither confirmed nor refuted.
- 2026-12-15: The HDFS models score block-id sessions, which the demo shop's log does not have → the demo benchmark uses a window detector fitted on 30 healthy minutes (app/ml/window_detector.py); the public-dataset models stay for HDFS-style logs.
- 2026-12-21: The manual check of every presented hypothesis was done by the assistant (owner delegated the benchmark), with the rule fixed in BENCHMARK.md §3 before the test run; bias disclosed, κ vs the pre-registered rubric reported, owner re-check listed as an owner item.
- 2026-12-22: Error-analysis fixes (harness: end incidents at cleanup; retrieval: wider k / lower cut-off + cause-over-symptom instruction) are chosen but NOT applied: an honest evaluation needs new incidents (≈ 7 h collection + 1 h CPU per configuration). Headline numbers stay those of the frozen configuration.
- 2026-12-22: Interface = Jinja2 with no JavaScript (masterbook suggests HTMX): the three user tasks need no partial updates and a page with `script-src 'none'` cannot run a script injected through a log line or model output; cost: a full reload per feedback click (docs/USABILITY.md §5).
- 2026-12-22: Feedback is exported for evaluation only after the owner reviews it (reviewed_label), with the user's label kept beside it; unreviewed opinions never enter a dataset and never retrain anything automatically (docs/FEEDBACK.md).
- 2026-12-09: Prompt-injection defence = untrusted-data framing in the prompt + input guard v1.1 (a line that reads like an order to an AI is replaced by a placeholder before the model sees it, listed in `withheld_line_ids`, and the incident is sent on for analysis; the stored log line is unchanged) + schema validation and an output rule (`security_suspected` needs authentication evidence) (docs/SECURITY.md).

- 2026-12-22: API = 4 uvicorn processes (WEB_CONCURRENCY, `API_WORKERS`): one process missed p95 under 20 concurrent clients (660 ms); the UI dev secret is shared through Redis so a session works on every process (P0).
- 2026-12-22: Ingest inserts one batch with a single `INSERT ... SELECT FROM unnest(...)` instead of executemany (500 statements per batch); live detection links sessions the same way, which also removed the 65,535 bind-parameter limit that stalled detection (P0, P1).
- 2026-12-22: A shared 5 s circuit breaker skips Redis after a failure (rate limiter fails open, enqueue left to the sweeper); an unreachable or full database answers 503 + Retry-After: 5 instead of 500 (P1).
- 2026-12-22: Analysis results are fenced: a run writes its trace and result only while the row is still `analysing` under its claim, so a run reclaimed after a clock jump can never overwrite the newer result (P1, CRITIC #3).
- 2026-12-22: One source may hold at most 10 waiting incidents (INCIDENT_MAX_PENDING_PER_SOURCE) so one key holder cannot starve the others (P2, own adversarial finding).
- 2026-12-22: The RQ worker exiting on a Redis failure is handled by Docker's restart policy, not code; the production profile runs the analysis worker as a container with the same policy (P1).

## Milestone audit 1 (E4, 2026-12-06) — triage
Raw outputs (verbatim, local models): docs/agents/audits/audit1_critic.md (gemma3:4b),
audit1_tester.md (qwen3:4b), audit1_atlas.md (qwen3:4b). Quality of the audit itself: CRITIC judged
the README text only (it never reached the check outputs in the pack) and returned REJECT mainly on
"regex redaction is best effort"; TESTER spent its 1,500-token budget reasoning and stopped before
the gap table; ATLAS (16,159 prompt tokens, 29 min on CPU) restated the status table and also hit
the 1,500-token limit before its recommendation. All three are recorded as limits of 4B models with
a 16–20k context on CPU, not hidden; the decision below is from Claude's review of the evidence.
Lesson for Audit 2 (Week 8): one short evidence pack per question (≤ 6k tokens) and
num_predict ≥ 3,000, or qwen3:8b with Docker stopped.
Accepted / rejected findings (Claude review against the evidence):
- ACCEPT (CRITIC 8) Redaction is regex best effort → already a documented risk with 7 strict
  xfails; no real personal data is ingested; revisit before any real deployment (Week 15 hardening).
- ACCEPT (CRITIC 10) HDFS/BGL are old research datasets → stated in README limits; keep.
- REJECT (CRITIC 2) "metrics lack intervals" → contradicted by the evidence: every Week 5+ test
  number carries a 1,000-sample bootstrap CI (app/ml/evaluate.py, tests/test_evaluate.py).
- REJECT (CRITIC 1, 3, 5, 6, 7, 9, 11) → wording of the README, not design faults; no action.
- TESTER (partial): D1 tests listed as skipped → stale; D1 is implemented and its 18 tests pass
  (week04.txt: 228 passed).
Gaps found by the Claude review (scheduled):
1. Offline/online parity is untested: training sessions come from raw files parsed offline, while
   serving (Week 8+) will read template IDs from Postgres. → add a parity test (same 1,000 lines
   through the API+worker and through build_sessions; identical template sequences) in Week 8.
2. HDFS test is cleaner than train/val (1.46% vs 3.2–3.5% anomalies) → the F1 threshold tuned on
   validation may not transfer; report threshold-free PR-AUC next to F1 and the random-guess line.
3. BGL drift (77% UNK test events) → BGL results are secondary and always carry the caveat.
Decision: GO for Week 5 (Phase 1 gates all passed; no fix blocks the ML weeks).

## Milestone audit 2 (I4, 2026-12-08) — triage
Raw outputs (verbatim, qwen3:8b, Docker stopped, one evidence pack of ~7k tokens):
docs/agents/audits/audit2_critic.md, audit2_tester.md, audit2_atlas.md; the first ATLAS run
degenerated (invented task rows "D3".."D100") and is kept as audit2_atlas_run1_degenerate.md.
Full triage in docs/GATE_W8.md. Summary:
- CRITIC (REJECT): 4 distinct points, all quoted from FUSION.md's own reasons for not serving
  fusion → agreed and already acted on; its verdict is rejected because fusion is not served.
- TESTER: A5 not started → agreed (owner's task). "No tests" for evaluation, fusion, serving,
  end to end → rejected, factually wrong (8 + 8 + 14 tests and the 6 self-checks of the e2e run).
- ATLAS (GO; 1-4 done, 5 pending) → agreed; its claim that fusion shows the LSTM contributing is
  rejected (fusion is worse than LR alone).
Lesson: give agents the file names of the tests, not only the pytest total, and cap the ATLAS
answer to the gate table, or small models fill gaps with invented rows.
Decision: GO for Weeks 9-16 with the scope guards in docs/GATE_W8.md.

## Milestone audit 3 (M4, 2026-12-14) — triage
Raw outputs (verbatim, qwen3:8b): docs/agents/audits/audit3_critic.md, audit3_tester.md,
audit3_atlas.md. Full triage in docs/GATE_W12.md. Summary:
- CRITIC (APPROVE WITH CHANGES): "improve SCRIBE / loosen its checks" → rejected (would bend the
  criterion; even the most lenient reading is 0.86); the fact-checker bug it hints at was fixed.
  Fixed order, bounded rounds and the deadline are deliberate → rejected with reasons.
- TESTER: SCRIBE end-to-end tests → already measured by run_e2e; new tests O18, O19, E6 cover the
  code-built report. Its "gate fails below 90%" misreads the criterion (below 90% → shrink).
- ATLAS: criterion table and decision agree (SCRIBE off at runtime); its Weeks 13-16 plan
  degenerated into repetition and is not used.
Decision: three runtime LLM roles (SCOUT, DETECTIVE, JUDGE) + code-built report.

## Open risks (trigger, mitigation)
- qwen3:8b (DETECTIVE) is 6.7 GB in RAM; with other models loaded free RAM fell to 0.6 GB and one DETECTIVE call took 213 s → keep_alive 0 for DETECTIVE/JUDGE/SCRIBE, stop Docker for LLM runs; fallback qwen3:4b, then fewer retries.
- Ollama does not cancel a request when the client times out; a stalled call kept the model busy (run 2: one SCRIBE call 1 h 2 min) → done in Week 12: the client unloads the model (keep_alive 0) after a timeout before retrying (tests L14-L15).
- The laptop sleeps on idle (Modern Standby) and froze one 30-run incident for 1 h 38 min → hold a keep-awake request during long runs (used for the whole Week 13 capture and every LLM run).
- JUDGE misses small corruptions (changed number 2/6, irrelevant line 3/6) → the interface labels "supported" as evidence, not proof; Week 13 measured it: no-JUDGE gave identical top-1/top-3 on all 40 incidents; JUDGE marked every wrong first hypothesis "supported" (it checks support, not cause vs symptom).
- LLM latency varies between identical runs on this laptop (SCOUT ~40%, SCRIBE 1.9× between runs 3 and 4; Docker Desktop can start itself mid-run, so the benchmark now records it) → compare configurations only within one run; report medians of ≥ 2 runs.
- SCOUT held-out macro-F1 0.650 is below the 0.70 goal; weakest class `unknown` (F1 0.40; 10 of 24 application errors predicted unknown), then `network` and `application_error` (0.62) → Week 11 adds retrieval context (similar past incidents) and re-evaluates on a NEW held-out set, not the used one.
- Injection gaps: non-English instructions (E04, French) and forged log lines that imitate the system's own format (E09/E10) pass the guard → schema validation and the JUDGE stay mandatory; do not act automatically on SCOUT output.
- Docker Desktop starts itself (at login, and once in the middle of benchmark run 4) and takes ~2.5 GB → check `docker info` before any timed LLM run; llm_bench.py flags it in the report.
- Redaction is regex-based best effort (7 documented gaps as strict xfails) → do not ingest real personal data without review.
- LSTM truncated-session blind spot (28% of HDFS test anomalies) and g = 9 one step before a recall cliff → do not use the LSTM alone; fuse with a count-vector model (Week 8); retrain/re-tune if the false-positive rate drifts.
- BGL template drift (77% UNK on test) → any BGL model result is an upper bound on how a stale model behaves; retraining cadence needed.
- DETECTIVE never received a runbook on the public BGL/HDFS dev bundles (their faults are not in the demo-stack corpus) → measured in Week 13 on demo-stack incidents: no benefit (no-retrieval top-1 13/24 vs 9/24, inside the noise); the generic pool runbook crowds out the specific ones (docs/ERROR_ANALYSIS.md).
- DETECTIVE hallucination patterns (restating the symptom as the cause, speculation from routine lines, padding citations) → JUDGE (Week 12) checks every claim against only its cited lines.
- Low free RAM at idle (0.9 GB of 15.7 GB measured) → close other apps / limit Docker (WSL) memory before running LLMs; re-measure in A2.
- The benchmark harness's shutdown of the shop can join a fault's incident (4 of 15 test misses) → disclosed as a harness artefact; fix 1 in docs/ERROR_ANALYSIS.md before any new collection.
- Repository lives inside OneDrive → raw data stored at %USERPROFILE%\LogSentinelData and linked as `data` junction (not synced).

- A killed analysis worker leaves its incident `analysing` for 30 min (STALE_S = 2 × the incident deadline) before the sweeper reclaims it → accepted; a heartbeat-based reclaim is future work (docs/RELIABILITY.md).
- No free-disk alert: a full Postgres volume makes ingest answer 503 until someone frees space (no data lost) → monitor disk on any real deployment (docs/DEPLOY.md).
- Load margin is thin (worst p95 190 ms vs 200 ms) and throughput was measured only at the offered 2,500 lines/s; processing (~1,250 lines/s) is half the ingest rate, so a sustained peak grows the queue → disclosed as limits in docs/FINAL_REPORT.md.
- One key holder can still fill its own 10 waiting-incident slots (accepted; revoke the key) (docs/SECURITY.md).

## Blockers
- none

## Next 3 actions (with deadlines)
1. Owner: open the 42 runbook source URLs (docs/RAG.md §1), Explain-Backs and MENTOR quizzes for Weeks 9-13, ATLAS checks (Weeks 12-13 gates), re-check benchmark/manual_check.csv and docs/ERROR_ANALYSIS.md (AI-done L0) — Sun 27 Dec 2026
2. Week 16 (Q): final report, deployment guide tested from a clean clone, documentation, demo script, fresh-clone acceptance, retrospective; owner: three usability sessions (docs/USABILITY.md §2), ATLAS checks for Weeks 14-15, week15-done tag
3. Owner: A5 self-diagnostic, open Explain-Backs for Weeks 0-8, then the weekNN-done tags — Sun 27 Dec 2026
