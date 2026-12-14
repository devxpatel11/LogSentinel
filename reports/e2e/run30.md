# End-to-end pipeline, 30 dev incidents

Run 2026-12-14 21:38; models: {'scout': 'llama3.2:3b', 'detective': 'qwen3:8b', 'judge': 'gemma3:4b', 'scribe': 'phi4-mini'}.

| role | valid after <= 2 retries | 95% Wilson | kill line 0.90 |
|---|---|---|---|
| scout | 30/30 = 1.00 | [0.89, 1.00] | ok |
| detective | 30/30 = 1.00 | [0.89, 1.00] | ok |
| judge | 55/55 = 1.00 | [0.93, 1.00] | ok |
| scribe | 16/29 = 0.55 | [0.38, 0.72] | below |

Final states: {'DONE': 29, 'FALLBACK': 1}. Per-incident time: median 162.3 s, p90 385.0 s, max 5940.8 s.
Reports with a verified cause: 29/30; DETECTIVE rounds per incident: {1: 30}; incidents with a runbook above the cut-off: 0.

| incident | source | label | SCOUT | state | verified | rounds | report | s |
|---|---|---|---|---|---|---|---|---|
| inc-8bb7b917eb8f | BGL | network | network | DONE | True | 1 | deterministic | 310.62 |
| inc-2874e86555e2 | BGL | application_error | application_error | DONE | True | 1 | deterministic | 197.06 |
| inc-079e78d02fa2 | BGL | unknown | unknown | DONE | True | 1 | scribe | 388.12 |
| inc-2dfac72940fe | BGL | application_error | application_error | DONE | True | 1 | deterministic | 471.11 |
| inc-d2866ddb56a2 | BGL | network | network | DONE | True | 1 | scribe | 167.38 |
| inc-8c4008930d1a | BGL | application_error | application_error | DONE | True | 1 | deterministic | 156.49 |
| inc-bc73bd2d797b | BGL | network | network | DONE | True | 1 | scribe | 126.22 |
| inc-ccb031fc660c | BGL | application_error | unknown | DONE | True | 1 | deterministic | 112.97 |
| inc-9790a2ddaca4 | BGL | application_error | application_error | DONE | True | 1 | deterministic | 118.67 |
| inc-5b8eaee80d9c | BGL | application_error | application_error | DONE | True | 1 | scribe | 82.03 |
| inc-e005fd42bbcc | BGL | application_error | application_error | DONE | True | 1 | deterministic | 159.27 |
| inc-982dc40a0f8a | BGL | application_error | unknown | DONE | True | 1 | scribe | 303.48 |
| inc-1f80e8b8cee1 | BGL | network | network | DONE | True | 1 | scribe | 134.0 |
| inc-3ca4508793d3 | BGL | unknown | unknown | DONE | True | 1 | scribe | 223.36 |
| inc-abe5c18ed68c | BGL | network | network | DONE | True | 1 | deterministic | 134.53 |
| inc-bfc18c2e59f5 | BGL | configuration | configuration | DONE | True | 1 | scribe | 141.64 |
| inc-13a95eaedb97 | BGL | configuration | application_error | DONE | True | 1 | scribe | 132.44 |
| inc-039506473de4 | BGL | unknown | unknown | DONE | True | 1 | scribe | 222.69 |
| inc-848ed5ff27f2 | BGL | configuration | application_error | DONE | True | 1 | scribe | 129.81 |
| inc-bcce0a0e04a0 | BGL | network | application_error | DONE | True | 1 | deterministic | 109.75 |
| inc-7905a4fd0803 | BGL | application_error | unknown | DONE | True | 1 | scribe | 165.3 |
| inc-99a98fd04c72 | BGL | network | dependency_failure | DONE | True | 1 | scribe | 89.49 |
| inc-2e9a953647e5 | BGL | application_error | unknown | DONE | True | 1 | scribe | 252.11 |
| inc-188975008eaf | BGL | network | network | DONE | True | 1 | deterministic | 117.7 |
| inc-7778ef19e28c | BGL | application_error | application_error | DONE | True | 1 | deterministic | 122.39 |
| inc-7018f53bc72b | BGL | unknown | unknown | DONE | True | 1 | scribe | 221.25 |
| inc-f37635b23b02 | BGL | configuration | configuration | DONE | True | 1 | deterministic | 169.97 |
| inc-fb329000228c | BGL | unknown | unknown | FALLBACK | False | 1 | None | 5940.75 |
| inc-c8f6c7ed8023 | BGL | unknown | unknown | DONE | True | 1 | scribe | 343.94 |
| inc-df8d9d646ce8 | BGL | unknown | unknown | DONE | True | 1 | deterministic | 384.97 |
