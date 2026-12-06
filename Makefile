# LogSentinel task shortcuts. Windows: `mingw32-make <target>`; Linux/macOS: `make <target>`.
# PYTHON defaults to the project virtualenv when present.
ifneq ($(wildcard .venv/Scripts/python.exe),)
PYTHON ?= .venv/Scripts/python.exe
else ifneq ($(wildcard .venv/bin/python),)
PYTHON ?= .venv/bin/python
else
PYTHON ?= python
endif
DATASET ?= HDFS

.PHONY: help test lint sessions features train_baselines_full train_baselines report_baselines \
        train_mlp train_lstm eval_lstm_val

help:
	@echo "test | lint | sessions | features | train_baselines_full | train_baselines"
	@echo "report_baselines | train_mlp | train_lstm | eval_lstm_val   (DATASET=$(DATASET))"

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

sessions:
	$(PYTHON) ml/training/build_sessions.py --dataset $(DATASET) $(if $(filter BGL,$(DATASET)),--window 100,)

features:
	$(PYTHON) ml/training/build_features.py --dataset $(DATASET)

# Tune on validation and run the ONE final test evaluation per model (refuses a second time).
train_baselines_full:
	$(PYTHON) ml/training/train_baselines.py --dataset $(DATASET)

# F3: reproduce the best configs from their seeds; fails unless test F1 is within +-0.01.
train_baselines:
	$(PYTHON) ml/training/train_baselines.py --dataset $(DATASET) --reproduce

report_baselines:
	$(PYTHON) ml/training/report_baselines.py

train_mlp:
	$(PYTHON) ml/training/train_mlp.py --dataset $(DATASET) --seeds 0 1 2

train_lstm:
	$(PYTHON) ml/training/train_lstm.py --dataset $(DATASET) --seeds 0 1 2

eval_lstm_val:
	$(PYTHON) ml/training/eval_detector.py --dataset $(DATASET) --split val
