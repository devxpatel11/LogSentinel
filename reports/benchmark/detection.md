# Detection on the fault-injection benchmark

Window model: {'window_s': 30, 'fit_windows': 59, 'templates': 11, 'max_bad': 0, 'median_volume': 604.0}

| healthy data (never used for fitting) | windows | flagged | per window | per hour |
|---|---|---|---|---|
| healthy reference, minutes 30-60 | 60 | 0 | 0.0 | 0.0 |
| normal prefix of every run | 404 | 0 | 0.0 | 0.0 |

Runs with a detected incident: 40/40.

| unit | split | detected | time to detection (s) | incidents in run | bundle lines |
|---|---|---|---|---|---|
| bad_config-r1 | dev | True | 16.728 | 1 | 4 |
| bad_config-r2 | dev | True | 22.42 | 1 | 4 |
| bad_config-r3 | test | True | 8.568 | 1 | 7 |
| bad_config-r4 | test | True | 21.116 | 1 | 7 |
| bad_config-r5 | test | True | 1.24 | 1 | 5 |
| cpu_stress-r1 | dev | True | 15.797 | 3 | 8 |
| cpu_stress-r2 | dev | True | 33.303 | 3 | 6 |
| cpu_stress-r3 | test | True | 37.028 | 1 | 11 |
| cpu_stress-r4 | test | True | 37.402 | 2 | 11 |
| cpu_stress-r5 | test | True | 22.258 | 1 | 11 |
| db_down-r1 | dev | True | 26.886 | 2 | 6 |
| db_down-r2 | dev | True | 24.59 | 1 | 5 |
| db_down-r3 | test | True | 4.241 | 1 | 6 |
| db_down-r4 | test | True | 3.683 | 2 | 5 |
| db_down-r5 | test | True | 24.27 | 2 | 4 |
| dep_5xx-r1 | dev | True | 16.315 | 2 | 11 |
| dep_5xx-r2 | dev | True | 15.143 | 1 | 11 |
| dep_5xx-r3 | test | True | 7.72 | 3 | 6 |
| dep_5xx-r4 | test | True | 15.745 | 1 | 11 |
| dep_5xx-r5 | test | True | 13.967 | 2 | 7 |
| disk_full-r1 | dev | True | 7.945 | 2 | 10 |
| disk_full-r2 | dev | True | 19.349 | 2 | 10 |
| disk_full-r3 | test | True | 23.055 | 2 | 10 |
| disk_full-r4 | test | True | 30.547 | 3 | 6 |
| disk_full-r5 | test | True | 29.41 | 1 | 10 |
| net_delay-r1 | dev | True | 9.986 | 3 | 4 |
| net_delay-r2 | dev | True | 23.219 | 2 | 6 |
| net_delay-r3 | test | True | 21.479 | 1 | 4 |
| net_delay-r4 | test | True | 5.395 | 3 | 5 |
| net_delay-r5 | test | True | 21.256 | 1 | 6 |
| oom-r1 | dev | True | 12.502 | 2 | 11 |
| oom-r2 | dev | True | 1.008 | 2 | 11 |
| oom-r3 | test | True | 11.908 | 2 | 11 |
| oom-r4 | test | True | 24.429 | 2 | 11 |
| oom-r5 | test | True | 4.09 | 1 | 11 |
| pool_exhaust-r1 | dev | True | 10.11 | 3 | 5 |
| pool_exhaust-r2 | dev | True | 7.5 | 2 | 5 |
| pool_exhaust-r3 | test | True | 30.567 | 1 | 6 |
| pool_exhaust-r4 | test | True | 31.323 | 2 | 4 |
| pool_exhaust-r5 | test | True | 18.642 | 2 | 4 |
