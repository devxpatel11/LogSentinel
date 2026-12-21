# TESTER review — week14_o2_tester_feedback_run2 (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 4217, "output_tokens": 362, "seconds": 302, "evidence": ["app/api/incidents.py::def save_feedback::# ---- routes", "app/feedback_export.py", "docs/FEEDBACK.md", "tests/test_feedback_export.py"]}

## Prompt

TASK: Design tests for the feedback and export pipeline.
INPUT: Labels correct, incorrect, unsure; JSONL export of reviewed rows only. The endpoint, export code, policy and my current tests are below.
CONSTRAINTS: At least 8 tests: valid label stored; invalid label rejected; note length 500 and 501; repeated feedback from the same key on the same hypothesis (define update or reject); export includes only reviewed rows; export is deterministic; no key data in the export; large export streams without loading everything into memory. Compare with my existing tests and list any case they miss. Rejection condition.
OUTPUT: table (case | covered by which existing test or MISSING), pytest code for any missing case, rejection condition.
DONE-WHEN: every case is covered.
Keep the table to at most 15 rows, one row per distinct case; never list variants of the same case (character sets, lengths) as separate rows. Keep the whole answer under 900 words.


## Output

| Case | Covered by which existing test or MISSING | pytest code for any missing case | Rejection condition |
|------|--------------------------------------------|-----------------------------------|---------------------|
| Valid label stored | F1 | - | Any unreviewed row in the export |
| Invalid label rejected | F2 | - | Any unreviewed row in the export |
| Note length 500 | F3 | - | Any unreviewed row in the export |
| Note length 501 | F3 | - | Any unreviewed row in the export |
| Repeated feedback from the same key on the same hypothesis | F4 | - | Any unreviewed row in the export |
| Export includes only reviewed rows | F5 | - | Any unreviewed row in the export |
| Export is deterministic | F6 | - | Any unreviewed row in the export |
| No key data in the export | F7 | - | Any unreviewed row in the export |
| Large export streams without loading everything into memory | F8 | - | Any unreviewed row in the export |
| Exported line validates against the export schema | F9 | - | Any unreviewed row in the export |

### Missing Cases

| Case | pytest code |
|------|-------------|
| Empty note is stored as NULL | `test_f3b_empty_note_is_null_and_length_counts_characters` |
| 500 emoji characters are accepted | `test_f3b_empty_note_is_null_and_length_counts_characters` |
| 501 emoji characters are rejected | `test_f3b_empty_note_is_null_and_length_counts_characters` |

### Rejection Condition

Any unreviewed row in the export means the feature is not done.
