# Reproducing the results (Week 15, P3)

One command rebuilds the features from the raw data, retrains every final model from its frozen
configuration and seed, and checks the test F1 values against the ones reported:

```
make reproduce            # = python ml/reproduce.py --dataset HDFS
```

(`make` is not installed on the Windows reference laptop; the runs below used the target's own
command, `.venv/Scripts/python.exe ml/reproduce.py --dataset HDFS`.)

## What it does

1. **Checksums.** Every input listed in `docs/data.sha256` must exist and match; otherwise it
   prints `STOP: input checksum mismatch; nothing was rebuilt or trained` and exits with code 2.
   Checked on a copy of `anomaly_label.csv` with one byte appended:
   `reports/reproduce/tamper_check.txt` (exit 2; the real data was not touched).
2. **Environment.** Python, platform, processor, torch thread count, package versions, git commit
   and whether the working tree had uncommitted changes, printed and stored with the result.
3. **Rebuild.** Sessions and features are rebuilt into `data/reproduce/HDFS` (never over the
   canonical `data/processed/HDFS`) and compared file by file on content: arrays by name, dtype
   and shape for `.npz`/`.npy`, parsed JSON without the build timestamp.
4. **Models.** Logistic regression, random forest, PCA, Isolation Forest, the MLP (3 seeds) and
   the LSTM (3 seeds) are retrained with `--reproduce`: frozen hyperparameters, thresholds and
   seeds, no tuning and no new model selection. Each run evaluates the test split and is logged
   in the test ledger as `purpose=reproduction`, never as a new final result.
5. **Ledger check.** `ml/evaluate.py --check-only`: every final model still used the test set
   exactly once.
6. **Export.** Every final and reproduction MLflow run is written as JSON to
   `reports/mlflow_runs.json`.

The result goes to `reports/reproduce/run_<UTC time>.json` and `reports/reproduce/latest.json`.
When a previous `latest.json` exists, the per-model F1 differences between the two runs are
added (the masterbook's two-run check, tolerance +-0.01). Seeds: `random`, NumPy and torch are
seeded in each training script, and the data loaders use seeded generators.

## Environment

| Item | Value |
|---|---|
| Machine | Windows 11, Intel Core i7-13700H (14 cores), 16 GB RAM, CPU only |
| Python | 3.12.4 |
| Packages (exact, all in `requirements-lock.txt`) | numpy 2.5.5, scipy 1.18.1, scikit-learn 1.9.1, torch 2.15.0+cpu (14 threads), mlflow 3.18.0, drain3 0.9.11, pandas 3.1.2 |

Install the same environment:

```
python -m pip install --no-deps -r requirements-lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
python -m pip install --no-deps -e .
```

`--no-deps` is needed because drain3 0.9.11 declares `cachetools==4.2.1` while MLflow needs
`cachetools>=5,<8`; drain3 only uses functions that exist in both (its tests pass), so the lock
file pins 7.x and pip must not re-resolve it.

## Results: two consecutive runs (2026-12-22)

| Model | Final test F1 (ledger) | Run 1 | Run 2 | Largest difference |
|---|---:|---:|---:|---:|
| logreg | 0.9952 | 0.9952 | 0.9952 | 0.0000 |
| random_forest | 0.9773 | 0.9773 | 0.9773 | 0.0000 |
| pca | 0.8724 | 0.8724 | 0.8724 | 0.0000 |
| isolation_forest | 0.1752 | 0.1752 | 0.1752 | 0.0000 |
| mlp_seed0 / 1 / 2 | 0.9952 / 0.9955 / 0.9952 | same | same | 0.0000 |
| lstm_seed0 / 1 / 2 | 0.7320 / 0.7025 / 0.7076 | same | same | 0.0000 |

- **Both runs: `REPRODUCED`.** All 10 rebuilt session and feature files were identical in
  content to the canonical ones; every model's F1 equalled the ledger value to every printed
  digit; between the two runs the largest absolute difference was 0.0
  (`vs_previous_run.max_abs_diff` in `reports/reproduce/latest.json`).
- **Ledger:** `test ledger OK: 12 final models, each evaluated once; 33 reproduction runs`
  (8 from the Week 5 baseline check, 5 from an interrupted first attempt described below, and
  10 from each of the two runs).
- **Git state:** run 1 on commit `2b4277a` with a clean working tree; run 2 on the same commit,
  with run 1's result files not yet committed (no code changed between them).
- **Files:** `reports/reproduce/run_20261222T060435Z.json`, `run_20261222T061353Z.json`,
  `latest.json`; `reports/mlflow_runs.json` (45 runs: 12 final, 33 reproduction).

**Different hardware.** On this machine the results were identical to the last digit. On another
CPU, another thread count or another torch build the neural models (MLP, LSTM) can differ
slightly, because floating-point sums are not associative and parallel kernels may add in a
different order; the +-0.01 tolerance is meant to absorb that. The classical models are
deterministic given the seed. The thread count is recorded with every run so a difference can
be traced.

## CPU runtime (reference laptop)

| Step | Run 1 | Run 2 |
|---|---:|---:|
| Rebuild sessions (11,175,629 HDFS lines, drain3) | 189 s | 190 s |
| Rebuild features | 6 s | 6 s |
| Baselines (4 models) | 17 s | 17 s |
| MLP (3 seeds) | 61 s | 62 s |
| LSTM (3 seeds) | 271 s | 272 s |
| **Total** | **556 s** | **559 s** |

## Problems found while making it work

- **Build timestamp.** The first attempt found every array identical but marked
  `features/meta.json` as different: the file records when it was built. Like the write times
  inside `.npz` files, the `built` key is now left out of the comparison
  (`tests/test_reproduce.py::test_json_digest_ignores_the_build_time_only`). That attempt was
  stopped after five models; its five ledger rows (all equal to the final values) stay in the
  append-only ledger.
- **User paths in the report.** The logged rebuild commands contained the absolute path of the
  working folder; the two reports were rewritten to repo-relative paths, and the script now logs
  them that way (`test_logged_commands_carry_no_absolute_paths`).
