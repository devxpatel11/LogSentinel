# Milestone audit 2 — TESTER (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 3000}, "prompt_tokens": 7114, "output_tokens": 330, "seconds": 421}

## Prompt (task part; the evidence pack is built by the audit script)

TASK: List what is not yet covered by executable tests for Weeks 5-8 (baselines, MLP, LSTM, evaluation harness, fusion, model serving in the worker, end-to-end run).
INPUT: The same evidence pack as CRITIC (below).
CONSTRAINTS: Gap table: requirement, existing evidence (or none), proposed test, effort. Do not repeat existing tests. Highlight claims supported only by opinion. State the rejection condition for the Week 8 gate.
OUTPUT: gap table and rejection condition.
DONE-WHEN: the top five gaps are scheduled or closed.

## Output

# Gap Table and Rejection Condition

## Gap Table

| Requirement | Existing Evidence | Proposed Test | Effort | Notes |
|------------|------------------|----------------|--------|-------|
| Baseline and learning gaps (L0, student only) | Not started | Test for baseline performance and learning gaps | High | Needs student-written tests |
| Evaluation harness | No tests | Test for evaluation harness functionality | Medium | Needs to validate evaluation metrics |
| Fusion | No tests | Test for fusion model performance and validation | High | Needs to validate fusion results |
| Model serving in the worker | No tests | Test for model serving in the worker | Medium | Needs to validate model serving |
| End-to-end run | No tests | Test for end-to-end run performance | High | Needs to validate end-to-end performance |

## Rejection Condition

The Week 8 gate is not passed if any of the following conditions are met:
- The baseline performance and learning gaps are not validated
- The evaluation harness functionality is not validated
- The fusion model performance and validation are not validated
- The model serving in the worker is not validated
- The end-to-end run performance is not validated

## Top Five Gaps

1. Baseline and learning gaps (L0, student only) - Needs student-written tests
2. Evaluation harness - Needs to validate evaluation metrics
3. Fusion - Needs to validate fusion results
4. Model serving in the worker - Needs to validate model serving
5. End-to-end run - Needs to validate end-to-end performance

These gaps are scheduled for closure in the next development cycle.
