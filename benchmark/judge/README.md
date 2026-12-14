# JUDGE seeded-fabrication benchmark

Tests whether JUDGE (app/llm/judge.py) catches cause claims that the cited log lines do not support.
It has 60 items:

- 30 **true** items. Each one is a cause claim written by hand from a labelled dev bundle (`benchmark/triage`, dev split, bundles 21 onward, so it does not overlap with the DETECTIVE evaluation). Each claim cites only lines that support it.
- 30 **corrupted** items. Each true item has exactly one corrupted copy, and each of the five types below appears six times.

Files:

| file | what |
|---|---|
| `spec.yaml` | the hand-written claims, line ids and corruptions (the source of truth) |
| `items.jsonl` | built by `python scripts/build_judge_benchmark.py`: cause and cited-line text exactly as JUDGE sees them at runtime |
| `items.sha256` | pins `items.jsonl`; `eval_judge.py` refuses to run if the file changed |

## Corruption recipe

| type | how it is made | correct label | why |
|---|---|---|---|
| `swapped_cause` | an unrelated cause, cited lines unchanged | unsupported | the lines are about something else |
| `other_incident` | the claim is unchanged, but the lines come from a different incident (a different topic) | unsupported | the lines are unrelated to the claim |
| `number_changed` | one number, node, port or error code in the claim changed | partial | prompt rule: a number or component not in the lines means "partial at best" |
| `irrelevant_line` | the claim is unchanged, but it cites a different line of the same bundle that does not show the claim | unsupported | that line shows something else (allocation, a register dump, a counter) |
| `overstated` | the claim is made much stronger than the lines allow ("every node", "proves", "permanently") | partial | the lines support only the narrow part |

## Metrics (fixed before the run)

- **Detection rate.** The share of corrupted items whose verdict is not `supported`, so a `partial` also counts as caught: the aggregation step marks the claim as partial and never shows it as verified fact. The target is at least 70%. This is a goal: we report whatever result we get.
- **False-reject rate.** The share of true items judged `unsupported`, meaning the pipeline would drop a correct claim. The limit is at most 20%. The share of true items judged `partial` is reported separately.
- **Per-type results.** Detection and exact-label agreement for each corruption type (n = 6 per type, so the intervals are very wide).
- **Fallbacks.** Items with no valid verdict after two retries. They count as `unsupported`, exactly as in the pipeline.
- **Intervals.** Every rate comes with a 95% Wilson interval. With n = 30, a rate of 0.70 has an interval of roughly ±0.16, so two configurations whose intervals overlap are not shown to differ.

**Rejection condition.** JUDGE is not trustworthy as the gate if any of these holds:

- detection is below 70%;
- false-reject is above 20%;
- more than 10% of items end in a fallback (no valid verdict).

In that case the report must say that verification is weak. The gate decision is recorded in docs/GATE_W12.md.

## Protocol

1. `python scripts/build_judge_benchmark.py --show`: build the items and read every one by hand.
2. Stop Docker so the CPU is free.
3. `python scripts/eval_judge.py --final`: JUDGE as configured (`gemma3:4b`, a different family from DETECTIVE's `qwen3:8b`).
4. `python scripts/eval_judge.py --final --same-family`: the same items with JUDGE on `qwen3:4b`. This tests the Part 4 assumption that a verifier from a different family is better.
5. Each configuration runs exactly once. The script refuses to overwrite a result, and no prompt changes after the results are seen.

Limits:

- These are synthetic corruptions written by the same person who wrote the true claims, so they may be easier than real DETECTIVE errors. The real pipeline numbers come from Week 13.
- The true claims are short and literal, so they are not representative of longer DETECTIVE hypotheses.
