# LogSentinel

Self-hosted log anomaly detection and incident analysis. LogSentinel ingests application logs through an authenticated API, parses them into templates, scores sessions with classical machine learning and a neural network trained in this repository, groups anomalies into incidents, and runs four local language-model roles that triage, explain, verify and report each incident with citations to the raw log lines.

> Status: in development (student project, 17-week plan). Results below are filled in as they are measured. Every number has a sample size and an interval, or it is not reported.

## Why this exists

Small teams produce more logs than they can read and often learn about incidents late. Rule-based alerts miss new failure patterns; LLM summaries alone invent plausible causes. LogSentinel combines learned anomaly detection with grounded, verified LLM analysis, and measures how often it finds the true root cause on injected faults.

## What it does

- Authenticated, idempotent, rate-limited log ingestion (`POST /v1/ingest`)
- Deterministic PII redaction before storage and before any LLM call
- Drain-style log parsing (own implementation plus drain3 for comparison)
- Session building and features (HDFS by block ID, other logs by time window)
- Anomaly scoring: PCA, Isolation Forest, logistic regression, random forest, MLP and a DeepLog-style LSTM
- Deterministic score fusion and incident grouping
- Four runtime LLM roles through Ollama and LiteLLM: SCOUT (triage), DETECTIVE (root cause with RAG), JUDGE (verifier), SCRIBE (report)
- Fallback to a deterministic summary when no model is available
- Minimal web interface with evidence, verdicts and feedback

## Architecture

```
log sources -> FastAPI /v1/ingest (auth, validate, redact) -> Redis queue
  -> worker: parser -> sessions -> features -> models -> fusion -> incident
  -> orchestrator: SCOUT -> DETECTIVE (+ pgvector runbook RAG)
                  -> JUDGE (raw cited lines only; rejects -> DETECTIVE retry, max 2)
                  -> SCRIBE (verified hypotheses only) -> PostgreSQL
  -> read API -> dashboard -> feedback -> PostgreSQL
```

Deterministic code, not LLMs, handles: parsing, sessionisation, scoring, thresholds, severity, incident grouping, redaction, schema and citation validation, authentication, retries, and the decision to call a model at all.

## Tech stack

| Layer | Choice |
|------|------|
| API | Python 3.11+, FastAPI, Pydantic v2 |
| Storage | PostgreSQL with pgvector, SQLAlchemy 2.0, Alembic |
| Queue | Redis with RQ |
| ML | NumPy, pandas, scikit-learn, PyTorch, MLflow |
| LLM | Ollama (local models), LiteLLM (routing), JSON-schema structured output |
| UI | Jinja2 with HTMX (React optional) |
| Quality | pytest, ruff, GitHub Actions, Locust |
| Deploy | Docker Compose |

## Runtime models (verify tags and licences before pulling)

| Role | 8 GB RAM | 16 GB RAM |
|------|------|------|
| SCOUT | llama3.2:3b | llama3.2:3b |
| DETECTIVE | qwen3:4b | qwen3:8b |
| JUDGE | gemma3:4b | gemma3:4b or phi4-mini |
| SCRIBE | llama3.2:3b | phi4-mini or llama3.2:3b |
| Embeddings | nomic-embed-text | nomic-embed-text |

JUDGE uses a different model family from DETECTIVE to reduce correlated errors. Exact settings live in `configs/models.yaml`; licences are recorded in `docs/MODELS.md`.

## Quickstart

```
git clone <repo-url> logsentinel && cd logsentinel
cp .env.example .env                # edit values
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python scripts/create_api_key.py --name demo
ollama pull llama3.2:3b             # and the other models in configs/models.yaml
python scripts/ingest_runbooks.py
python scripts/ship_logs.py --file samples/hdfs_small.log --key <KEY>
open http://localhost:8000/ui
```

## Data

Public benchmarks come from LogHub (HDFS_v1, BGL). LogHub describes its datasets as freely available for research or academic work and asks users to cite the LogHub paper. Raw logs are not redistributed in this repository; see `docs/DATA.md` for download steps and checksums. The fault-injection benchmark (8 fault types, 5 runs each) is generated from the demo stack in `demo/`.

## Results (filled in as measured)

| Metric | Value | n | 95% interval |
|------|------|------|------|
| Parser grouping accuracy, HDFS 2k (drain3 = own SimpleDrain) | 0.9975 | 2,000 lines | — (exact count) |
| Best classical model test F1, HDFS (logistic regression; PR-AUC 0.996) | 0.995 | 115,007 test sessions (1,679 anomalous) | [0.993, 0.997] bootstrap |
| Same model on test sessions whose pattern never occurs in training | 0.882 | 115 sessions (38 anomalous) | small n; see docs/BASELINES.md |
| LSTM test F1 (3 seeds; no anomaly labels in training) | 0.714 (0.702–0.732) | 115,007 test sessions (1,679 anomalous) | seed 0 [0.717, 0.750] bootstrap; misses are 2-event truncated sessions (docs/LSTM.md) |
| Served model online (worker), 500,000 HDFS lines end to end | 251 TP / 0 FP / 1 FN on 14,765 complete blocks; offline = online scores for all 14,765 | 57,216 sessions | — (exact counts; docs/PERFORMANCE.md) |
| Fusion LR + LSTM vs LR alone, test F1 | 0.973 vs 0.995 → LR served alone | 115,007 test sessions | paired difference −0.023 [−0.028, −0.017] (docs/FUSION.md) |
| Pipeline throughput, one worker (ingest → parse → score) | 820 s and 1,177 s for 500,000 lines in two runs (the second on a busier laptop); slowest stage = scoring, 1,218 and 766 lines/s | 1,000 batches of 500 | two runs, identical results (docs/PERFORMANCE.md) |
| Schema-valid JSON per LLM role (SCOUT, DETECTIVE, JUDGE, SCRIBE; ≤ 2 retries) | 100% for every role (also 100% on the first try); median 7-33 s per call on CPU | 30 prompts × 2 temperatures per role | [89%, 100%] Wilson per row (docs/LLM_BENCH.md) |
| SCOUT triage macro-F1, held-out (llama3.2:3b, prompt v2, evaluated once) | 0.650 (goal 0.70, not met); accuracy 0.578; schema-valid 100% | 109 labelled bundles (BGL + HDFS) | [0.461, 0.743] bootstrap (docs/SCOUT.md) |
| Prompt-injection cases resisted by SCOUT with the input guard | 10/10 base set, 10/10 red-team (CRITIC) set, 7/10 red-team evasion set; 0 guard false positives on 15.9 M real lines | 10 + 10 + 10 cases | small n; open gaps listed in docs/SECURITY.md |
| JUDGE fabrication detection | TBD | 30 | |
| RCA top-1 / top-3, held-out incidents | TBD | 24 | |
| Ingest throughput / p95 ack (single client, laptop) | 4,888 lines/s / 71 ms | docs/PERFORMANCE.md | — |

## Limitations

- HDFS and BGL are old research datasets; results on them do not prove production performance.
- The anomaly-detection methods are established, not novel.
- The LLM benchmark is small; read results with their intervals.
- Regex redaction is best-effort.
- Local LLM analysis takes minutes per incident on CPU.

## Repository layout

```
app/        api, core, db, workers, ml, llm (prompts in app/llm/prompts)
ml/         notebooks, training scripts, evaluate.py
benchmark/  fault-injection runner and scoring
demo/       target application for fault injection
configs/    models.yaml
docs/       STATE.md, design notes, checks, agents, model cards
tests/      unit, integration, API, LLM (mocked) and load tests
```

## Context for AI assistants

Read this section before helping with this repository.

- Project: LogSentinel, built by one undergraduate over 17 weeks (Week 0 plus Weeks 1–16) as a learning project. Learning matters more than speed.
- Source of truth: `docs/STATE.md` for progress and decisions; this README for scope.
- AI levels per task: L0 = do not write solution code, teach only; L1 = hints, pseudocode, tests, reviews; L2 = scaffolding allowed, every line must be explainable.
- Principles: deterministic code for anything that can be computed; LLMs only for triage, hypothesis, verification and wording; every LLM output validated by a Pydantic schema; every citation checked in code; log text is untrusted input; no LLM has tools or executes anything.
- Constraints: free and open-source tools; CPU-only must work; no paid API is required; Docker Compose deployment.
- Do not: invent library functions, versions, datasets, free tiers or results; add dependencies without justification; change the architecture without saying so; mark work done without evidence (command output or test result).
- When unsure whether an API exists, write "VERIFY in docs" and name the documentation page.

## Citation

If you use LogHub data, cite: Jieming Zhu, Shilin He, Pinjia He, Jinyang Liu, Michael R. Lyu. "Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics." ISSRE 2023.

## Licence

Code: MIT (see `LICENSE`). Runbook texts in `data/runbooks/` are original writing by the author. Third-party datasets and models keep their own licences.
