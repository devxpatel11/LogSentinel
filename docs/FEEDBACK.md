# Feedback loop and policy (O2)

People who read an incident can say whether each hypothesis is right. This page sets out what happens to that answer and, just as important, what never happens to it.

## Where feedback comes from

You can give feedback in two places:

- the web page of an incident, using the "correct / incorrect / unsure" buttons under each hypothesis or under the whole incident;
- the API: `POST /v1/incidents/{id}/feedback` with `{"hypothesis_id": "H1"|"H2"|"H3"|null, "label": "correct"|"incorrect"|"unsure", "note": "<= 500 characters"}`.

The labels form a closed set. Anything else is rejected with 422, and so is a note longer than 500 characters.

Feedback is stored with these rules:

- There is one row per (incident, hypothesis, API key), in table `feedback` (migration 0010).
- If the same key answers again, its row is replaced, not duplicated. The API returns 200 instead of 201 and `"replaced_earlier": true`. A person can change their mind, but one key cannot outvote others by clicking many times.
- Changing an answer clears any earlier review, so the new answer must be reviewed again.

## Policy

1. **Feedback is an opinion, not a label.** A user's click may be wrong: they may be guessing, rushed, or misreading. Every row keeps the user's `label` and a separate `reviewed_label` that only the owner sets, with `python scripts/review_feedback.py --id N --label ...`. The two may differ; both are kept.
2. **Only reviewed rows leave the database.** `python scripts/export_feedback.py --out data/feedback.jsonl` exports a row only when `reviewed_label` is set. Unreviewed rows are never exported, never used in a benchmark and never shown as ground truth.
3. **What reviewed feedback may be used for:**
   - It may extend the evaluation benchmarks, for example a new labelled bundle in `benchmark/triage`, or a true or false claim for the JUDGE benchmark.
   - Optionally, and only for hypotheses reviewed as `correct`, it may become an incident-memory row with a `confirmed_cause` (L4). The L4 ablation decides whether that memory is switched on at all.
4. **Feedback never triggers training.** No model, prompt, threshold or detector is retrained or changed automatically from feedback. Any change goes through the normal path: edit, evaluate on dev, then judge on data that the change did not see.
5. **No key material in exports.** The export contains:
   - the incident;
   - the hypothesis and its cited lines;
   - JUDGE's verdict;
   - both labels;
   - the note;
   - the bundle.

   It contains no API key, key hash, key id or key name, and the tests check this.

## Why this matters (label noise)

If unreviewed clicks were fed back automatically, one confident but wrong user could slowly teach the system their mistake. The system would then look more accurate on its own feedback while becoming less accurate in reality. Review before use keeps the evaluation data trustworthy.

## Export format

The export is JSON Lines. Each line is validated against `app/feedback_export.py: ExportRow` before it is written. Key order is sorted and rows are ordered by (incident, hypothesis, feedback id), so exporting twice gives byte-identical files.

```json
{"bundle": {...}, "category": "dependency_failure", "cause": "The database stopped accepting connections.",
 "cited_lines": [{"id": 2, "text": "... connection refused"}], "hypothesis_id": "H1",
 "incident_id": "inc-...", "judge_verdict": "supported", "label": "correct", "note": null,
 "source": "demo", "user_label": "correct"}
```

The export streams rows in batches of 500, so the table is never loaded into memory at once. Tests are in `tests/test_feedback_export.py` (F1–F9 and F3b). A blank note is stored as no note (NULL), through the API as through the web form, and the 500 limit counts characters, not bytes (F3b).

## TESTER review (O2, local model, verbatim)

`docs/agents/reviews/week14_o2_tester_feedback.md` (qwen3:8b, temperature 0). The first run listed the required cases correctly, found two real gaps (an empty note; notes with non-ASCII characters), and then repeated one row ("Note length 500 and 501 with non-ASCII characters and …") until the 2,500-token cap. It is kept verbatim. Both gaps were closed: blank notes are now normalised to NULL in `save_feedback`, and test F3b checks the empty note, 500 emoji (accepted) and 501 emoji (rejected). Its "repeated feedback … (reject)" row asks for a policy choice; the policy above is *update* (one row per key and hypothesis), tested in F4.

The re-run (`week14_o2_tester_feedback_run2.md`: same model, evidence and task, plus "at most 15 rows, one row per distinct case") mapped every required case to an existing test (F1–F9, F3b) and gave the rejection condition "any unreviewed row in the export means the feature is not done", which is what F5 checks.
