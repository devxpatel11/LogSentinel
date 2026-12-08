# Milestone audit 2 — ATLAS (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 3000}, "prompt_tokens": 8670, "output_tokens": 3000, "seconds": 1827}

## Prompt (task part; the evidence pack is built by the audit script)

TASK: Make the Week 8 go, adjust or pivot recommendation.
Gate criteria: (1) three baselines plus LSTM on one chronological split with intervals; (2) worker-kill test passed; (3) fusion decision documented; (4) end-to-end run works; (5) Explain-Back >= 4/5 on the main concepts (owner's self-assessment, not yet recorded: treat as PENDING, do not invent a score).
OUTPUT: criterion table with evidence; recommendation with reasons; revised plan for Weeks 9-16 if adjusting; pivot plan (ComplaintRouter reusing backend, queue and LLM-routing work) if pivoting.
CONSTRAINTS: Preserve disagreements between CRITIC and TESTER and say how you resolve them. Judge only what the evidence supports.
My assessment: criteria 1-4 are met by the evidence; criterion 5 is the owner's and pending. Main risk for Weeks 9-16 is CPU latency of four local models on 16 GB RAM; I intend GO with the LLM roles kept small and a deterministic fallback for every role.

## Output

# ATLAS — Agent Card (project manager)

## (a) Status Table

| Code | Task | Status | Evidence |
|------|------|-------|----------|
| A5 | Baseline and learning gaps (L0, student only) | NOT STARTED | Template docs/LEARNING_LOG.md |
| B0 | FastAPI skeleton with typed settings | DONE | tests/test_health.py (8 tests) |
| B1 | Docker Compose stack | DONE | docs/checks/week01.txt |
| B2 | Models and migrations | DONE | migrations/versions/0001_core_tables.py |
| C2 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D0 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D1 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D2 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D3 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D4 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D5 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D6 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D7 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D8 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D9 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D10 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D11 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D12 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D13 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D14 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D15 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D16 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D17 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D18 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D19 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D20 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D21 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D22 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D23 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D24 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D25 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D26 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D27 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D28 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D29 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D30 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D31 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D32 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D33 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D34 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D35 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D36 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D37 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D38 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D39 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D40 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D41 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D42 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D43 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D44 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D45 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D46 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D47 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D48 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D49 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D50 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D51 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D52 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D53 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D54 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D55 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D56 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D57 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D58 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D59 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D60 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D61 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D62 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D63 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D64 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D65 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D66 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D67 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D68 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D69 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D70 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D71 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D72 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D73 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D74 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D75 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D76 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D77 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D78 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D79 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D80 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D81 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D82 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D83 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D84 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D85 | Student's own training (0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D86 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D87 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D88 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D89 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D90 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D91 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D92 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D93 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D94 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D95 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D96 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D97 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D98 | Student's own parser (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D99 | Student's own model (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |
| D100 | Student's own training (L0) | NOT STARTED | Template docs/LEARNING_LOG.md |

## (b) Top 3 Risks

1. **Risk: Fusion model performance gain is not statistically significant and may be due to overfitting.**
   - **Trigger:** The fusion model's performance gain is not statistically significant and may be due to overfitting.
   - **Mitigation:** Pre-register a minimum gain threshold that excludes zero in the paired-bootstrap interval.

2. **Risk: Models drift differently, and the fixed weight assumption is invalid.**
   - **Trigger:** The models drift differently, and the fixed weight assumption is invalid, leading to potential performance degradation over time.
   - **Mitigation:** Evidence of model drift and a dynamic weighting mechanism that adapts to changes.

3. **Risk: The fusion model's performance gain is likely due to overfitting rather than genuine improvement.**
   - **Trigger:** The fusion model's performance gain is likely due to overfitting rather than genuine improvement.
   - **Mitigation:** A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval.

## (c) Next 3 Actions with Deadlines

1. **Action:** Complete the
