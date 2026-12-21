# Fault-injection benchmark split (N2, fixed before any data was captured)

Written on 2026-12-14, before the first fault run. The rule, not the data, decides the split:

| runs | split | incidents | use |
|---|---|---|---|
| 1-2 of every fault | **dev** | 16 | reading logs, tuning the window detector's rules, prompt checks, L4 ablation |
| 3-5 of every fault | **test** | 24 | scored ONCE with the final configuration (`benchmark/score.py --split test --final`) |

Rules:
* Nothing is tuned after looking at a test incident (its logs, bundle or pipeline output). If a
  change is ever made after that, every result after it is labelled **post-hoc**.
* The healthy reference (`data/benchmark/healthy`, 60 min) is split in time: the first 30 min
  fit the window detector, the second 30 min measure the healthy-data false-positive rate.
* The 5-minute normal prefix of every run is also healthy data and is reported separately as a
  second false-positive measurement.
