# Milestone audit 3 — TESTER (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 3000}, "prompt_tokens": 5627, "output_tokens": 351, "seconds": 401}

## Prompt (task part; the evidence pack is built by the audit script)

TASK: List what is not yet covered by executable tests for Weeks 9-12.
INPUT: The same evidence pack as CRITIC (below).
CONSTRAINTS: Gap table: requirement, existing test (or none), proposed test, effort. Do not repeat existing tests (they are listed by name). Highlight claims supported only by opinion. State the rejection condition for the Week 12 gate.
OUTPUT: gap table and rejection condition.
DONE-WHEN: the top five gaps are scheduled or closed.

## Output

# Gap Table for Weeks 9-12

| Requirement | Existing Test (or none) | Proposed Test | Effort | Rejection Condition |
|------------|--------------------------|----------------|--------|----------------------|
| SCRIBE validity in end-to-end runs | test_scribe.py (s5, s1, s3, s4, s6, s7) | (E) test_scribe_e2e_validity | Low | SCRIBE validity in end-to-end runs must be ≥ 90% |
| SCRIBE report passes checks | test_scribe.py (s2, s3, s4, s5, s6, s7) | (E) test_scribe_e2e_report_passes | Low | SCRIBE report must pass all checks in end-to-end runs |
| SCRIBE fails due to invented numbers | test_scribe.py (f2) | (E) test_scribe_e2e_invented_numbers | Low | SCRIBE must not invent numbers in end-to-end runs |
| SCRIBE fails due to invented timestamps | test_scribe.py (f3) | (E) test_scribe_e2e_invented_timestamps | Low | SCRIBE must not invent timestamps in end-to-end runs |
| SCRIBE fails due to invented hostnames | test_scribe.py (f4) | (E) test_scribe_e2e_invented_hostnames | Low | SCRIBE must not invent hostnames in end-to-end runs |

# Rejection Condition for Week 12 Gate

The Week 12 gate is not passed if SCRIBE validity in end-to-end runs is below 90%. This means that the feature is not done.
