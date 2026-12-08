# Week 8 gate — go / adjust / pivot (I4)

Date: 2026-12-08. Inputs: weekly checks 5–8 (docs/checks/), cumulative health check
(docs/checks/cumulative_week08.txt), the final comparison (docs/BASELINES.md "Week 8 final"),
docs/FUSION.md, docs/PERFORMANCE.md, and Audit 2 run on local models
(docs/agents/audits/audit2_critic.md, audit2_tester.md, audit2_atlas.md, verbatim).

## Decision: **GO** (to Weeks 9–16, the LLM phase), with the scope guards below

## The five criteria

| # | Criterion | Met? | Evidence |
|---|---|---|---|
| 1 | Three baselines plus an LSTM on one chronological split, with intervals | Yes | `python ml/evaluate.py --final` (docs/checks/week08.txt): LR, RF, PCA, Isolation Forest, MLP ×3 seeds, LSTM ×3 seeds and two fusions on the same 115,007 test sessions (60/20/20 by session start time), F1 and PR-AUC with 1,000-resample bootstrap 95% CIs, first/second-half F1, paired bootstrap for 5 comparisons; test ledger: 12 final models, each evaluated once |
| 2 | Worker-kill test passed | Yes | docs/checks/week04.txt: `chaos_kill_worker.py --lines 50000` (3 worker kills) and `--mode redis` (3 Redis restarts): 50,000 accepted = 50,000 stored, 0 duplicates, all processed (`"ok": true`); docs/RELIABILITY.md. The Week 8 worker change (model preload in the parent) keeps the same fork-per-job design and the S15 test covers it |
| 3 | Fusion decision documented | Yes | docs/FUSION.md: three rules (OR, max, weighted) on validation-CDF-normalised scores; rule and cut-off chosen on validation; on test LR + LSTM 0.973 vs LR 0.995 (paired difference −0.023 [−0.028, −0.017]) and PCA + LSTM 0.861 vs PCA 0.872 → serve LR alone, store the LSTM score as evidence; tests/test_fusion.py |
| 4 | End-to-end run works | Yes | `e2e_hdfs_slice.py --lines 500000`, run twice on an emptied dev database (2026-12-07, and again for this gate check in docs/checks/week08.txt; reports/perf/e2e_HDFS_500000_run1.json and e2e_HDFS_500000.json): ingest → parse → session → score → anomaly_scores; 6/6 checks true (no failed jobs, every row tagged with the active model version, every session scored by both models, offline = online on 14,765 complete blocks for both models, every batch scored); 251 TP / 0 FP / 1 FN on complete blocks, identical in both runs (wall clock 820 s and 1,177 s; docs/PERFORMANCE.md) |
| 5 | Explain-Back ≥ 4/5 on the main concepts | **Pending (owner)** | Explain-Backs and MENTOR quizzes belong to the owner and cannot be produced by Claude. This criterion is not claimed. |

## Audit 2 — triage

Models: qwen3:8b, temperature 0, `think` off, the same evidence pack for all three agents
(weekly check summaries 5-7, the Week 4 chaos result, the final comparison table, FUSION.md §4
and §6-7, the 500k end-to-end JSON, the I3 performance block, STATE excerpts). Outputs are
committed verbatim.

**CRITIC** (`audit2_critic.md`, verdict REJECT, 10 findings; F06 repeats F03 word for word and
F07-F10 restate F02, so 4 distinct points):

| Finding | Decision |
|---|---|
| F01 "LR and PCA already catch every validation anomaly, so the LSTM cannot add recall" | **Agreed, already acted on.** This sentence is quoted from FUSION.md §4; it is why fusion is not served |
| F02/F05/F07-F10 the 0.0001 validation gain is overfitting; require a paired interval that excludes 0 | **Agreed, already acted on.** Quoted from FUSION.md §6 item 3, which already sets that rule for any future fusion |
| F03/F06 the models drift differently, a fixed weight is unsafe | **Agreed, already acted on.** FUSION.md §6 item 4 and LSTM.md §2.10 |
| F04 fusion PCA + LSTM is worse than PCA (−0.0114 [−0.0146, −0.0082]) | **Agreed**; it is the test result that confirmed the decision |
| Verdict: "do not proceed to the LLM phase until the fusion gain is fixed" | **Rejected.** Every finding argues against *serving fusion*, and fusion is not served: FUSION.md §7 serves logistic regression alone (test F1 0.995 [0.993, 0.997]) and keeps the LSTM score only as evidence. Nothing in the LLM phase depends on fusion. "What would change my mind" asks for a fusion gain, which is not needed for GO |

**TESTER** (`audit2_tester.md`, 5 gaps):

| Gap | Decision |
|---|---|
| A5 baseline and learning gaps (L0, student only): not started | **Agreed, owner's task.** It stays NOT STARTED in STATE.md; Claude does not write it |
| Evaluation harness, fusion, serving, end-to-end run: "No tests" | **Rejected as factually wrong.** The evidence pack gave the pytest total but not file names, and the model filled the gap with "none". Existing tests: `tests/test_evaluate.py` 8 (including a cross-check against scikit-learn's precision/recall/F1 added after the I0 review), `tests/test_fusion.py` 8, `tests/test_serving.py` 14 (S15 = model preload in the worker parent), and the end-to-end script asserts 6 checks itself, all true in `reports/perf/e2e_HDFS_500000.json` |
| Rejection condition "gate not passed if any of these is not validated" | **Accepted as the rule**; by the evidence above, the four technical items are validated |

**CRITIC vs TESTER disagreement.** CRITIC says the evidence is sufficient but the result (fusion)
is bad; TESTER says the evidence (tests) is missing. Resolved: TESTER's claim is checked against
the repository and is wrong for the four technical items; CRITIC's result is real and is the
reason fusion was dropped. Neither finding blocks the gate.

**ATLAS** (`audit2_atlas.md`, recommendation GO; criteria 1-4 DONE, 5 PENDING). The first
ATLAS run (`audit2_atlas_run1_degenerate.md`, kept verbatim) failed: it wrote a status table of
invented task codes "D3" to "D100" until the 3,000-token cap and never reached the criteria. The
re-run used the same model, pack and settings plus two prompt constraints ("the only table is the
5-row gate-criterion table", "under 900 words"); both prompts are in the files.

| ATLAS point | Decision |
|---|---|
| Criteria 1-4 DONE with evidence, 5 PENDING (owner) | **Agreed**; it matches the table above |
| "The fusion models have higher F1 than the LSTM alone, indicating that the LSTM is contributing" | **Rejected, wrong reasoning.** Fusion beats the LSTM only because logistic regression carries it; the right comparison is fusion vs the better single model, and there fusion is worse (−0.023 [−0.028, −0.017]). The LSTM contributes evidence (its rank), not detections |
| Disagreement "resolved" by accepting both the CRITIC and the TESTER claims | **Replaced** by the resolution above: the TESTER's "no tests" claim was checked against the repository and is wrong; the CRITIC's fusion result is right and already acted on |
| Revised Weeks 9-16 plan (integrate, optimise, test) | **Too generic to act on**; the concrete plan is the masterbook's Weeks 9-16 with the scope guards below |
| Pivot plan (ComplaintRouter) | Recorded; not needed because the decision is GO |

## Why GO and not ADJUST or PIVOT

1. **The technical criteria are met with measured evidence, twice where it matters.** The
   frozen comparison (12 models, each evaluated once on 115,007 test sessions, with intervals)
   was regenerated for this check, and the 500,000-line end-to-end run was repeated on an
   emptied database with identical results (6/6 checks, 14,765 blocks with online = offline
   scores, 251 TP / 0 FP / 1 FN).
2. **Nothing found by the audit blocks the next phase.** The CRITIC's case is against serving
   fusion, which is not served. The TESTER's missing tests exist. The only open item is the
   owner's Explain-Back (criterion 5), which Claude cannot and does not claim.
3. **ADJUST is not needed for the detector**: logistic regression reaches test F1 0.995
   [0.993, 0.997] online; the LLM phase explains and triages incidents that this detector
   already finds, so it builds on a working base.
4. **PIVOT would throw away a working pipeline** for no measured reason.

**Scope guards for Weeks 9-16 (the risks that could still force ADJUST later):**
* CPU latency of the local models on 16 GB RAM is the main unknown → Week 9 measures it
  (LLM_BENCH.md); if one incident takes more than about five minutes, use smaller models or
  fewer retries before anything else (masterbook J-CHECK rule).
* At most one large model loaded at a time; Docker is stopped for model-heavy runs.
* Every LLM role gets a schema check, a timeout and a deterministic fallback; any role below
  90% schema-valid is replaced before Week 10.
* Scoring throughput (766-1,218 lines/s, one worker) is enough for the replayed datasets; the
  executemany/stored-template/idle-scoring fixes stay scheduled for Week 15.
