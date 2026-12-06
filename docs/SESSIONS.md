# Sessions, features and splits (E1, E2)

Built by `ml/training/build_sessions.py` and `ml/training/build_features.py` (code in
`app/ml/sessions.py`, `app/ml/features.py`). Parser: drain3 (the `PARSER` default; see STATE.md).
Outputs live in `data/processed/<DS>/` (git-ignored, rebuilt with `make sessions features`).

## Grouping method

**HDFS, by block ID.** A regex `blk_-?\d+` finds the block IDs of every line. A session is all
events naming that block, in log order. Labels come from `preprocessed/anomaly_label.csv`. All
11,175,629 lines carry exactly one distinct block ID (`multi_block_lines: 0`; lines like
`Deleting block X file …/X` name the same block twice, which counts once), so no event is assigned
to two sessions.

**BGL, by fixed windows of 100 consecutive events** (file order, non-overlapping). A window is
anomalous if any of its lines is an alert (first field not `-`). The last 63 events do not fill a
window and are dropped. 34,470 normal lines have an empty message (the line ends after the level
field). They are real events, so they are kept with empty content: dropping them shifted every
window boundary after the first one.

## Counts

| | HDFS | BGL |
|---|---:|---:|
| Log lines | 11,175,629 | 4,747,963 |
| Sessions | 575,061 | 47,479 |
| Anomalous sessions | 16,838 | 4,802 |
| **Anomaly rate** | **2.93%** | **10.11%** |
| Templates (drain3) | 45 | 1,129 |
| Session length (min / median / p95 / max) | 2 / 19 / 28 / 298 | 100 (fixed) |
| Time span | 2008-11-09 20:35 to 2008-11-11 11:04 | 2005-06-03 to 2006-01-04 |
| Build time | 466 s | 76 s |

**Check (E1 testing):** the number of HDFS sessions, 575,061, equals the number of block IDs in the
label file, 575,061. No session lacks a label and no label lacks a session.

BGL's alert lines are 7.34% of all lines (348,460), but 10.11% of windows contain at least one,
because alerts cluster in bursts: one incident can fill several consecutive windows.

## Chronological splits (60 / 20 / 20 by session start time)

Ties on the cut timestamp stay in the same split. The vocabulary is fitted on train only; any
template first seen after the train cut maps to UNK (index 0).

| | Split | Sessions | Anomalous | Anomaly rate | From | To | UNK events |
|---|---|---:|---:|---:|---|---|---:|
| HDFS | train | 345,037 | 11,158 | 3.23% | 2008-11-09 20:35:18 | 2008-11-11 04:17:26 | 0 |
| HDFS | val | 115,017 | 4,001 | 3.48% | 2008-11-11 04:17:27 | 2008-11-11 07:42:33 | 13 |
| HDFS | test | 115,007 | 1,679 | **1.46%** | 2008-11-11 07:42:34 | 2008-11-11 11:04:13 | 0 |
| BGL | train | 28,487 | 2,855 | 10.02% | 2005-06-03 22:42:50 | 2005-07-28 19:16:16 | 0 |
| BGL | val | 9,496 | 1,142 | 12.03% | 2005-07-28 19:16:19 | 2005-11-03 23:23:56 | 414,749 (43.7%) |
| BGL | test | 9,496 | 805 | 8.48% | 2005-11-03 23:23:58 | 2006-01-04 03:00:23 | 730,905 (77.0%) |

Cut times (UTC): HDFS validation from 2008-11-11T04:17:27, test from 2008-11-11T07:42:34;
BGL validation from 2005-07-28T19:16:19, test from 2005-11-03T23:23:58. Seed 42 (recorded; the
split itself is deterministic). Normal-only training subsets: HDFS 333,879 sessions, BGL 25,632.
All leakage tests (`tests/test_split_leakage.py`) pass on both real datasets.

### Two findings that matter for the ML weeks

1. **HDFS test is cleaner than train** (1.46% vs 3.23% anomalies). A threshold tuned on validation
   (3.48%) will see half as many positives on test, so precision can drop even if the model is
   unchanged. The random-guess PR-AUC on test is 0.0146, not 0.029.
2. **BGL drifts heavily.** 519 templates appear in the test period that never occur in training,
   and they make up 77% of test events. The largest are `iar <*> dear <*>` (257,877 events, the
   continuation lines of alignment-exception storms), interrupt-statistics messages (135,092 each)
   and `ciod` errors. A count model sees most test windows as "mostly UNK". This is real
   behaviour of the system, not a parser bug, and it is why HDFS is the primary dataset for
   Weeks 5–7. BGL results are reported with this caveat.

## Why window size is a risk

On BGL the window *is* the unit being labelled, so its size changes the problem. With 100 events,
one alert line labels the 99 normal events around it as anomalous. A very large window raises the
anomaly rate and blurs where the fault is. A very small window can split one incident across
windows and cut the surrounding context, so the "precursor" events land in a normal window. Sizes
counted in events also mean different durations at different times: 100 events during an
alert storm cover milliseconds, while 100 events on a quiet day cover hours. A result reported
for one window size therefore does not transfer to another; the ICSE 2022 study by Le and Zhang
found grouping a significant factor. HDFS avoids the choice because the block ID is a natural
session, but its sessions still vary from 2 to 298 events.
