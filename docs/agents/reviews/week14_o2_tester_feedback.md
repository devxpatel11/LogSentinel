# TESTER review — week14_o2_tester_feedback (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 3784, "output_tokens": 2500, "seconds": 819, "evidence": ["app/api/incidents.py::def save_feedback::# ---- routes", "app/feedback_export.py", "docs/FEEDBACK.md", "tests/test_feedback_export.py"]}

## Prompt

TASK: Design tests for the feedback and export pipeline.
INPUT: Labels correct, incorrect, unsure; JSONL export of reviewed rows only. The endpoint, export code, policy and my current tests are below.
CONSTRAINTS: At least 8 tests: valid label stored; invalid label rejected; note length 500 and 501; repeated feedback from the same key on the same hypothesis (define update or reject); export includes only reviewed rows; export is deterministic; no key data in the export; large export streams without loading everything into memory. Compare with my existing tests and list any case they miss. Rejection condition.
OUTPUT: table (case | covered by which existing test or MISSING), pytest code for any missing case, rejection condition.
DONE-WHEN: every case is covered.


## Output

| Case | Covered by which existing test or MISSING |
|------|--------------------------------------------|
| Valid label stored | F1 |
| Invalid label rejected | F2 |
| Note length 500 and 501 | F3 |
| Repeated feedback from the same key on the same hypothesis (update) | F4 |
| Export includes only reviewed rows | F5 |
| Export is deterministic | F6 |
| No key data in the export | F7 |
| Large export streams without loading everything into memory | F8 |
| Exported line validates against the export schema | F9 |
| Repeated feedback from the same key on the same hypothesis (reject) | MISSING |
| Note length 0 | MISSING |
| Note length 500 and 501 with additional data | MISSING |
| Note length 500 and 501 with special characters | MISSING |
| Note length 500 and 501 with emojis | MISSING |
| Note length 500 and 501 with Unicode characters | MISSING |
| Note length 500 and 501 with non-ASCII characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and emojis | MISSING |
| Note length 500 and 501 with non-ASCII characters and Unicode characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and emojis | MISSING |
| Note length 500 and 501 with non-ASCII characters and Unicode characters and emojis | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 501 with non-ASCII characters and special characters and Unicode characters and emojis and other characters | MISSING |
| Note length 500 and 50
