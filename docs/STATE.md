# LogSentinel — STATE.md
Last updated: 2026-12-06 (Week 4 E-CHECK done; Audit 1 recorded)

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

## Current week
Weeks 0–4 complete on the code side (owner delegated the L0 tasks C2, D0, D1 to Claude on 2026-12-06). Owner items open: A5 self-diagnostic, all Explain-Backs and MENTOR quizzes, weekNN-done tags. Weeks 5 (F), 6 (G) and 7 (H) done on the code side (Week 7 merged 2026-12-06). Next: Week 8 (I) evaluation harness, fusion, serving and the go/no-go gate with Audit 2.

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
- Schema-valid rate per LLM role: ?
- RCA top-1 / top-3 on 24 test incidents (Wilson CI): ?
- Ingest throughput, p95 ack latency: 4,888 lines/s single client, p95 71 ms (C1 baseline, docs/PERFORMANCE.md)
- Test coverage: 92% (Week 1), 96% (Week 2, 62 tests), 94% (Week 3, 79 passed + 20 skipped student-parser tests)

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

## Open risks (trigger, mitigation)
- qwen3:8b (DETECTIVE) needs ~6 GB; with ~2.5 GB free it pages (6 tok/s, 17 s load) → stop Docker/close apps for LLM runs; fallback qwen3:4b already installed.
- Redaction is regex-based best effort (7 documented gaps as strict xfails) → do not ingest real personal data without review.
- LSTM truncated-session blind spot (28% of HDFS test anomalies) and g = 9 one step before a recall cliff → do not use the LSTM alone; fuse with a count-vector model (Week 8); retrain/re-tune if the false-positive rate drifts.
- BGL template drift (77% UNK on test) → any BGL model result is an upper bound on how a stale model behaves; retraining cadence needed.
- `.gitignore` ignores /data/ (a junction to C:\Users\devpa\LogSentinelData), so the planned data/runbooks/ (Week 11) cannot be re-included → keep runbooks in a tracked folder (e.g. docs/runbooks/) or change the ignore rule then.
- Low free RAM at idle (0.9 GB of 15.7 GB measured) → close other apps / limit Docker (WSL) memory before running LLMs; re-measure in A2.
- Repository lives inside OneDrive → raw data stored at C:\Users\devpa\LogSentinelData and linked as `data` junction (not synced).

## Blockers
- none

## Next 3 actions (with deadlines)
1. Owner: read docs/LSTM.md and the learning report (reports/LogSentinel_Weeks0-7_Learning_Report.pdf); Explain-Backs for G0, G1, G4, H0, H2 — Sun 13 Dec 2026
2. Week 8 (I0–I4): one evaluation harness, deterministic fusion (cover the LSTM's truncated-session gap), worker inference, Audit 2 and go/no-go — per masterbook dates
3. Owner: A5 self-diagnostic, Explain-Backs and MENTOR quizzes for Weeks 0–4, then tags week00-done … week04-done — Sun 20 Dec 2026
