# Data (A3)

## Source and terms

- Source: LogHub, https://github.com/logpai/loghub (full logs hosted on Zenodo record 8196385).
- Usage wording (LogHub README, read 2026-12-05): "These log datasets are freely available for research or academic work." and "For any usage or distribution of the datasets, please refer to the loghub repository URL https://github.com/logpai/loghub and cite the loghub paper where applicable."
- Raw logs are **not** committed or redistributed in this repository (`data/` is git-ignored).

## Citation

Jieming Zhu, Shilin He, Pinjia He, Jinyang Liu, Michael R. Lyu. "Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics." ISSRE 2023. (arXiv: https://arxiv.org/abs/2008.06448)

## What I am allowed to do with this data, and what I must not claim

LogSentinel is a learning and research project, which is exactly the use the LogHub wording allows
("freely available for research or academic work"). That wording does not grant commercial rights, so
if this project ever became a product, the HDFS and BGL data and any model trained on them would need
a separate permission check (or replacement data). Every report, README and model card that uses the
data cites the LogHub paper and links the repository. The raw logs are never committed, uploaded or
redistributed: they stay in `%USERPROFILE%\LogSentinelData`, and only checksums, line counts, small
quoted examples and derived numbers appear in the repository. I must not claim more than the data
supports: HDFS (2008, Amazon EC2 Hadoop) and BGL (2005, a Blue Gene/L supercomputer) are old research
logs with labels made for specific studies, so a high F1 here shows that a method works on these
benchmarks, not that it will work on modern production systems or on log formats it has never seen.

## Files

Local storage: `%USERPROFILE%\LogSentinelData` (outside OneDrive), linked into the repo as the
`data` directory junction so masterbook paths such as `data/raw/HDFS_v1/HDFS.log` work.

| File | Download link | Size | Lines (expected) | Lines (measured) | SHA-256 |
|------|------|------|------|------|------|
| data/raw/HDFS_v1/HDFS.log | https://zenodo.org/records/8196385/files/HDFS_v1.zip | 1,577,982,906 B (zip 186,645,559 B) | 11,175,629 | 11,175,629 | see docs/data.sha256 |
| data/raw/BGL/BGL.log | https://zenodo.org/records/8196385/files/BGL.zip | 743,185,031 B (zip 57,489,019 B) | 4,747,963 | 4,747,963 | see docs/data.sha256 |

2k annotated samples (for Week 3) in `data/samples/`, from the LogHub GitHub repository:
`HDFS_2k.log`, `HDFS_2k.log_structured.csv`, `HDFS_2k.log_templates.csv`, and the same three for BGL.
Note: `BGL_2k.log` has no trailing newline, so `wc -l` reports 1,999 for its 2,000 lines.

## Measured facts (2026-12-06, `scripts/verify_data.py`, result PASS)

- HDFS_v1: 575,061 distinct block IDs in the log = 575,061 rows in `preprocessed/anomaly_label.csv`
  (Normal 558,223; Anomaly 16,838 → 2.93% anomalous blocks).
- BGL: 348,460 alert lines of 4,747,963 (7.34%).
- The HDFS_v1 zip also contains `preprocessed/` (Event_traces.csv, HDFS.npz, templates). We do not use
  these pre-parsed features for our own models: we parse and sessionise ourselves (Weeks 3–4).

## Dataset notes

- HDFS_v1: labels are per block ID in a separate file (`anomaly_label.csv`, columns BlockId, Label = Normal/Anomaly).
- BGL: each line starts with a label field; `-` means non-alert, anything else is an alert category.

## How to verify

```
python scripts/verify_data.py          # streams both files, compares counts with the LogHub table
sha256sum -c docs/data.sha256
```

## What the project did with the data (final, Week 16)

| Step | What | Where |
|---|---|---|
| Parse | every HDFS and BGL line into templates with drain3 (and the own SimpleDrain on the 2k samples) | docs/LOGS.md |
| Sessionise | HDFS by block id (575,061 sessions), BGL in windows of 100 events | docs/SESSIONS.md |
| Split | HDFS chronologically 60/20/20 by session start; the test split used once per final model | docs/BASELINES.md, `reports/baselines/test_ledger.jsonl` |
| Train and evaluate | four classical models, an MLP and an LSTM on HDFS count and sequence features | docs/BASELINES.md, docs/LSTM.md, docs/MODEL_CARDS.md |
| Triage labels | 223 incident bundles from BGL alert tags and HDFS block labels | docs/LABELLING_GUIDE.md |
| Replay | slices of the HDFS test period sent through the ingest API for load tests and the deployment sample (`scripts/send_sample.py`) | docs/PERFORMANCE.md, docs/DEPLOY.md |

**Derived artefacts are not redistributed either.** Model files trained on LogHub data
(`models/`) and the rebuilt sessions and features (`data/processed/`, `data/reproduce/`) are
git-ignored, like the raw logs; the repository holds only code, configurations, checksums,
counts, metrics and a few short quoted lines. `make reproduce` (docs/REPRODUCE.md) rebuilds them
from the downloaded files.

**The fault-injection benchmark data is our own.** The 40 incidents of Week 13 come from the demo
shop in `demo/` run on this laptop (no third-party logs). The raw captures stay local in
`data/benchmark/` (git-ignored like all of `data/`, checksums in `data/benchmark/SHA256SUMS`); the
model outputs and scores derived from them are committed in `reports/benchmark/` and summarised
in docs/BENCHMARK.md.

**Licences in short.** Code: MIT (`LICENSE`). Runbook texts (`runbooks/`): original writing for
this project, summarising the official documentation each one links to; released under the same
MIT licence as the code. LogHub datasets: research and academic use, cite the LogHub paper.
Language models: each model's own licence (docs/MODELS.md).
