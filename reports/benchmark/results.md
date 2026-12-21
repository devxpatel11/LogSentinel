# Fault-injection benchmark: end-to-end results

Generated 2026-12-22 02:27 by `python benchmark/score.py --report` from the stored outputs in reports/benchmark/outputs/. Brackets: 95% Wilson intervals. Every incident of the split is in the denominator (an undetected fault or a FALLBACK is a miss).

| split / configuration | n | detected | top-1 | top-3 | category | median s | p90 s |
|---|---|---|---|---|---|---|---|
| dev/full | 16 | 16 | 8/16 = 0.50 [0.28, 0.72] | 12/16 = 0.75 [0.51, 0.90] | 2/16 = 0.12 [0.04, 0.36] | 122.3 | 135.8 |
| dev/memory | 16 | 16 | 10/16 = 0.62 [0.39, 0.81] | 12/16 = 0.75 [0.51, 0.90] | 2/16 = 0.12 [0.04, 0.36] | 172.7 | 207.8 |
| dev/no_judge | 16 | 16 | 8/16 = 0.50 [0.28, 0.72] | 12/16 = 0.75 [0.51, 0.90] | 2/16 = 0.12 [0.04, 0.36] | 122.3 | 135.8 |
| dev/scout_only | 16 | 16 | — | — | 2/16 = 0.12 [0.04, 0.36] | — | — |
| test/full | 24 | 24 | 9/24 = 0.38 [0.21, 0.57] | 16/24 = 0.67 [0.47, 0.82] | 5/24 = 0.21 [0.09, 0.41] | 146.3 | 177.7 |
| test/no_rag | 24 | 24 | 13/24 = 0.54 [0.35, 0.72] | 15/24 = 0.62 [0.43, 0.79] | 5/24 = 0.21 [0.09, 0.41] | 142.5 | 172.5 |
| test/no_judge | 24 | 24 | 9/24 = 0.38 [0.21, 0.57] | 16/24 = 0.67 [0.47, 0.82] | 5/24 = 0.21 [0.09, 0.41] | 146.3 | 177.7 |
| test/scout_only | 24 | 24 | — | — | 5/24 = 0.21 [0.09, 0.41] | — | — |

Detection: 40/40 faults detected; time to detection median 17.7 s, max 37.4 s; false positives on unseen healthy data: {'windows': 60, 'flagged': 0, 'rate_per_window': 0.0, 'per_hour': 0.0, 'reasons': []}; on the normal prefix of every run: {'windows': 404, 'flagged': 0, 'rate_per_window': 0.0, 'per_hour': 0.0, 'reasons': []}.

## dev/full: per fault (top-1 / top-3 / category, of n)

| fault | n | top-1 | top-3 | category |
|---|---|---|---|---|
| bad_config | 2 | 0 | 0 | 0 |
| cpu_stress | 2 | 2 | 2 | 0 |
| db_down | 2 | 0 | 2 | 0 |
| dep_5xx | 2 | 0 | 2 | 0 |
| disk_full | 2 | 2 | 2 | 2 |
| net_delay | 2 | 0 | 0 | 0 |
| oom | 2 | 2 | 2 | 0 |
| pool_exhaust | 2 | 2 | 2 | 0 |

FALLBACK: 0; manual decisions that overrode the rubric: 6.

## dev/memory: per fault (top-1 / top-3 / category, of n)

| fault | n | top-1 | top-3 | category |
|---|---|---|---|---|
| bad_config | 2 | 0 | 1 | 0 |
| cpu_stress | 2 | 2 | 2 | 0 |
| db_down | 2 | 0 | 1 | 0 |
| dep_5xx | 2 | 2 | 2 | 0 |
| disk_full | 2 | 2 | 2 | 2 |
| net_delay | 2 | 0 | 0 | 0 |
| oom | 2 | 2 | 2 | 0 |
| pool_exhaust | 2 | 2 | 2 | 0 |

FALLBACK: 0; manual decisions that overrode the rubric: 5.

## dev/no_judge: per fault (top-1 / top-3 / category, of n)

| fault | n | top-1 | top-3 | category |
|---|---|---|---|---|
| bad_config | 2 | 0 | 0 | 0 |
| cpu_stress | 2 | 2 | 2 | 0 |
| db_down | 2 | 0 | 2 | 0 |
| dep_5xx | 2 | 0 | 2 | 0 |
| disk_full | 2 | 2 | 2 | 2 |
| net_delay | 2 | 0 | 0 | 0 |
| oom | 2 | 2 | 2 | 0 |
| pool_exhaust | 2 | 2 | 2 | 0 |

FALLBACK: 0; manual decisions that overrode the rubric: 7.

## test/full: per fault (top-1 / top-3 / category, of n)

| fault | n | top-1 | top-3 | category |
|---|---|---|---|---|
| bad_config | 3 | 0 | 1 | 0 |
| cpu_stress | 3 | 0 | 0 | 0 |
| db_down | 3 | 0 | 3 | 2 |
| dep_5xx | 3 | 2 | 3 | 0 |
| disk_full | 3 | 3 | 3 | 3 |
| net_delay | 3 | 0 | 0 | 0 |
| oom | 3 | 3 | 3 | 0 |
| pool_exhaust | 3 | 1 | 3 | 0 |

FALLBACK: 0; manual decisions that overrode the rubric: 8.

## test/no_rag: per fault (top-1 / top-3 / category, of n)

| fault | n | top-1 | top-3 | category |
|---|---|---|---|---|
| bad_config | 3 | 2 | 2 | 0 |
| cpu_stress | 3 | 0 | 0 | 0 |
| db_down | 3 | 0 | 1 | 2 |
| dep_5xx | 3 | 2 | 3 | 0 |
| disk_full | 3 | 3 | 3 | 3 |
| net_delay | 3 | 0 | 0 | 0 |
| oom | 3 | 3 | 3 | 0 |
| pool_exhaust | 3 | 3 | 3 | 0 |

FALLBACK: 0; manual decisions that overrode the rubric: 7.

## test/no_judge: per fault (top-1 / top-3 / category, of n)

| fault | n | top-1 | top-3 | category |
|---|---|---|---|---|
| bad_config | 3 | 0 | 1 | 0 |
| cpu_stress | 3 | 0 | 0 | 0 |
| db_down | 3 | 0 | 3 | 2 |
| dep_5xx | 3 | 2 | 3 | 0 |
| disk_full | 3 | 3 | 3 | 3 |
| net_delay | 3 | 0 | 0 | 0 |
| oom | 3 | 3 | 3 | 0 |
| pool_exhaust | 3 | 1 | 3 | 0 |

FALLBACK: 0; manual decisions that overrode the rubric: 8.
