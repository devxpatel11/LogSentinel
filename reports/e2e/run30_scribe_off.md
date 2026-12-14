# End-to-end pipeline, 30 dev incidents

Run 2026-12-15 00:36; models: {'scout': 'llama3.2:3b', 'detective': 'qwen3:8b', 'judge': 'gemma3:4b', 'scribe': 'phi4-mini'}; SCRIBE off (report built by code).

| role | valid after <= 2 retries | 95% Wilson | kill line 0.90 |
|---|---|---|---|
| scout | 30/30 = 1.00 | [0.89, 1.00] | ok |
| detective | 30/30 = 1.00 | [0.89, 1.00] | ok |
| judge | 58/58 = 1.00 | [0.94, 1.00] | ok |
| scribe | not called | - | - |

Final states: {'DONE': 30}. Per-incident time: median 86.5 s, p90 169.7 s, max 195.5 s.
Reports with a verified cause: 30/30; DETECTIVE rounds per incident: {1: 30}; incidents with a runbook above the cut-off: 0.

| incident | source | label | SCOUT | state | verified | rounds | report | s |
|---|---|---|---|---|---|---|---|---|
| inc-8bb7b917eb8f | BGL | network | network | DONE | True | 1 | deterministic | 102.97 |
| inc-2874e86555e2 | BGL | application_error | application_error | DONE | True | 1 | deterministic | 57.09 |
| inc-079e78d02fa2 | BGL | unknown | unknown | DONE | True | 1 | deterministic | 195.52 |
| inc-2dfac72940fe | BGL | application_error | application_error | DONE | True | 1 | deterministic | 190.89 |
| inc-d2866ddb56a2 | BGL | network | network | DONE | True | 1 | deterministic | 62.03 |
| inc-8c4008930d1a | BGL | application_error | application_error | DONE | True | 1 | deterministic | 86.12 |
| inc-bc73bd2d797b | BGL | network | network | DONE | True | 1 | deterministic | 62.91 |
| inc-ccb031fc660c | BGL | application_error | unknown | DONE | True | 1 | deterministic | 57.0 |
| inc-9790a2ddaca4 | BGL | application_error | application_error | DONE | True | 1 | deterministic | 58.31 |
| inc-5b8eaee80d9c | BGL | application_error | application_error | DONE | True | 1 | deterministic | 56.2 |
| inc-e005fd42bbcc | BGL | application_error | application_error | DONE | True | 1 | deterministic | 86.14 |
| inc-982dc40a0f8a | BGL | application_error | unknown | DONE | True | 1 | deterministic | 163.31 |
| inc-1f80e8b8cee1 | BGL | network | network | DONE | True | 1 | deterministic | 59.17 |
| inc-3ca4508793d3 | BGL | unknown | unknown | DONE | True | 1 | deterministic | 171.09 |
| inc-abe5c18ed68c | BGL | network | network | DONE | True | 1 | deterministic | 62.91 |
| inc-bfc18c2e59f5 | BGL | configuration | configuration | DONE | True | 1 | deterministic | 154.23 |
| inc-13a95eaedb97 | BGL | configuration | application_error | DONE | True | 1 | deterministic | 89.12 |
| inc-039506473de4 | BGL | unknown | unknown | DONE | True | 1 | deterministic | 166.95 |
| inc-848ed5ff27f2 | BGL | configuration | application_error | DONE | True | 1 | deterministic | 86.14 |
| inc-bcce0a0e04a0 | BGL | network | application_error | DONE | True | 1 | deterministic | 56.89 |
| inc-7905a4fd0803 | BGL | application_error | unknown | DONE | True | 1 | deterministic | 118.97 |
| inc-99a98fd04c72 | BGL | network | dependency_failure | DONE | True | 1 | deterministic | 56.75 |
| inc-2e9a953647e5 | BGL | application_error | unknown | DONE | True | 1 | deterministic | 161.44 |
| inc-188975008eaf | BGL | network | network | DONE | True | 1 | deterministic | 57.0 |
| inc-7778ef19e28c | BGL | application_error | application_error | DONE | True | 1 | deterministic | 58.88 |
| inc-7018f53bc72b | BGL | unknown | unknown | DONE | True | 1 | deterministic | 169.72 |
| inc-f37635b23b02 | BGL | configuration | configuration | DONE | True | 1 | deterministic | 86.83 |
| inc-fb329000228c | BGL | unknown | unknown | DONE | True | 1 | deterministic | 152.41 |
| inc-c8f6c7ed8023 | BGL | unknown | unknown | DONE | True | 1 | deterministic | 150.09 |
| inc-df8d9d646ce8 | BGL | unknown | unknown | DONE | True | 1 | deterministic | 161.81 |
