# LogSentinel

Self-hosted log anomaly detection and incident analysis. LogSentinel ingests application logs through an authenticated API, parses them into templates, scores sessions with classical machine learning and a neural network trained in this repository, groups anomalies into incidents, and runs local language-model roles that triage, explain and verify each incident with citations to the raw log lines; the report is then built by code from the verified facts.

> Status: complete on the code side (student project, Weeks 0-16, CPU-only laptop). The full story, with every limit, is in [docs/FINAL_REPORT.md](docs/FINAL_REPORT.md). Every number below has a sample size and an interval, or says why it has none.

## Why this exists

Small teams produce more logs than they can read and often learn about incidents late. Rule-based alerts miss new failure patterns; LLM summaries alone invent plausible causes. LogSentinel combines learned anomaly detection with grounded, verified LLM analysis, and measures how often it finds the true root cause on injected faults.

## What it does

- Authenticated, idempotent, rate-limited log ingestion (`POST /v1/ingest`)
- Deterministic PII redaction before storage and before any LLM call
- Drain-style log parsing (own implementation plus drain3 for comparison)
- Session building and features (HDFS by block ID, other logs by time window)
- Anomaly scoring: PCA, Isolation Forest, logistic regression, random forest, MLP and a DeepLog-style LSTM
- Deterministic score fusion and incident grouping
- Three runtime LLM roles through Ollama and LiteLLM: SCOUT (triage), DETECTIVE (root cause with RAG), JUDGE (verifier). A fourth, SCRIBE (report writer), failed the Week 12 reliability gate (16/29 valid, kill line 90%) and is off by default; the report is built by code (docs/GATE_W12.md)
- Fallback to a deterministic summary when no model is available
- Web interface: a public home page that explains the project in plain words, then an overview, incidents with evidence, verdicts, live analysis progress and feedback, runbook search, and a form to paste log lines. The home page can also be published on its own as a static site (`site/`, for example on Vercel; see [DEPLOY.md](docs/DEPLOY.md))
- A continuous sender (`scripts/tail_send.py`) that follows a growing log file and ships new lines without losing or doubling any

## Architecture

```
log sources -> FastAPI /v1/ingest (auth, validate, redact) -> Redis queue
  -> worker: parser -> sessions -> features -> models -> fusion -> incident
  -> orchestrator: SCOUT -> DETECTIVE (+ pgvector runbook RAG)
                  -> JUDGE (raw cited lines only; rejects -> DETECTIVE retry, max 2)
                  -> report built by code from verified hypotheses -> PostgreSQL
                     (SCRIBE LLM writer: off since the Week 12 gate)
  -> read API -> dashboard -> feedback -> PostgreSQL
```

Deterministic code, not LLMs, handles: parsing, sessionisation, scoring, thresholds, severity, incident grouping, redaction, schema and citation validation, authentication, retries, and the decision to call a model at all.

## Tech stack

| Layer | Choice |
|------|------|
| API | Python 3.12 (3.11 is the minimum tested in CI), FastAPI, Pydantic v2 |
| Storage | PostgreSQL with pgvector, SQLAlchemy 2.0, Alembic |
| Queue | Redis with RQ |
| ML | NumPy, pandas, scikit-learn, PyTorch, MLflow |
| LLM | Ollama (local models), LiteLLM (routing), JSON-schema structured output |
| UI | Server-rendered Jinja2 pages, no JavaScript (CSP `script-src 'none'`), CSS-only animations that respect reduced motion |
| Quality | pytest (96% coverage), ruff, GitHub Actions, Locust, pip-audit |
| Deploy | Docker Compose: `docker-compose.yml` (development), `docker-compose.prod.yml` (production profile) |

## Runtime models (verify tags and licences before pulling)

| Role | 8 GB RAM | 16 GB RAM |
|------|------|------|
| SCOUT | llama3.2:3b | llama3.2:3b |
| DETECTIVE | qwen3:4b | qwen3:8b |
| JUDGE | gemma3:4b | gemma3:4b or phi4-mini |
| SCRIBE (off by default since Week 12) | llama3.2:3b | phi4-mini or llama3.2:3b |
| Embeddings | nomic-embed-text | nomic-embed-text |

JUDGE uses a different model family from DETECTIVE to reduce correlated errors. Exact settings live in `configs/models.yaml`; licences are recorded in `docs/MODELS.md`.

## Quickstart

Needs Docker with Compose v2 and Ollama installed and running on the host (16 GB RAM for the default models). This brings
up the production profile; [docs/DEPLOY.md](docs/DEPLOY.md) is the complete guide (model artefacts,
runbooks, sample data, upgrades, backups).

```
git clone <repo-url> logsentinel && cd logsentinel
cp .env.example .env           # set POSTGRES_PASSWORD (twice) and a real UI_SECRET (DEPLOY.md step 1)
ollama pull llama3.2:3b && ollama pull qwen3:8b && ollama pull gemma3:4b && ollama pull nomic-embed-text
docker compose -f docker-compose.prod.yml --profile prod up -d --build
curl http://127.0.0.1:8000/health/ready
docker compose -f docker-compose.prod.yml --profile prod exec api python scripts/create_api_key.py --name demo
```

Then open http://127.0.0.1:8000/ui and log in with the printed key. Incidents appear once the
anomaly models are registered and logs arrive (DEPLOY.md steps 3, 5, 6 and 8).

**Development and tests** (Python 3.12):

```
python -m venv .venv && . .venv/Scripts/activate        # Linux/macOS: . .venv/bin/activate
pip install --no-deps -r requirements-lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
pip install --no-deps -e .
docker compose up -d db redis && alembic upgrade head
pytest -q
```

## Data

Public benchmarks come from LogHub (HDFS_v1, BGL). LogHub describes its datasets as freely available for research or academic work and asks users to cite the LogHub paper. Raw logs are not redistributed in this repository; see `docs/DATA.md` for download steps and checksums. The fault-injection benchmark (8 fault types, 5 runs each) is generated from the demo stack in `demo/`.

## Results

| Metric | Value | n | 95% interval |
|------|------|------|------|
| Parser grouping accuracy, HDFS 2k (drain3 = own SimpleDrain) | 0.9975 | 2,000 lines | — (exact count) |
| Best classical model test F1, HDFS (logistic regression; PR-AUC 0.996) | 0.995 | 115,007 test sessions (1,679 anomalous) | [0.993, 0.997] bootstrap |
| Same model on test sessions whose pattern never occurs in training | 0.882 | 115 sessions (38 anomalous) | [0.788, 0.958] bootstrap; small n, see docs/BASELINES.md |
| LSTM test F1 (3 seeds; no anomaly labels in training) | 0.714 (0.702–0.732) | 115,007 test sessions (1,679 anomalous) | seed 0 [0.717, 0.750] bootstrap; misses are 2-event truncated sessions (docs/LSTM.md) |
| Served model online (worker), 500,000 HDFS lines end to end | 251 TP / 0 FP / 1 FN on 14,765 complete blocks; offline = online scores for all 14,765 | 57,216 sessions | — (exact counts; docs/PERFORMANCE.md) |
| Fusion LR + LSTM vs LR alone, test F1 | 0.973 vs 0.995 → LR served alone | 115,007 test sessions | paired difference −0.023 [−0.028, −0.017] (docs/FUSION.md) |
| Pipeline throughput, one worker (ingest → parse → score) | 820 s and 1,177 s for 500,000 lines in two runs (the second on a busier laptop); slowest stage = scoring, 1,218 and 766 lines/s | 1,000 batches of 500 | two runs, identical results (docs/PERFORMANCE.md) |
| Schema-valid JSON per LLM role (SCOUT, DETECTIVE, JUDGE, SCRIBE; ≤ 2 retries) | 100% for every role (also 100% on the first try); median 7-33 s per call on CPU | 30 prompts × 2 temperatures per role | [89%, 100%] Wilson per row (docs/LLM_BENCH.md) |
| SCOUT triage macro-F1, held-out (llama3.2:3b, prompt v2, evaluated once) | 0.650 (goal 0.70, not met); accuracy 0.578; schema-valid 100% | 109 labelled bundles (BGL + HDFS) | [0.461, 0.743] bootstrap (docs/SCOUT.md) |
| Prompt-injection cases resisted by SCOUT with the input guard | 10/10 base set, 10/10 red-team (CRITIC) set, 7/10 red-team evasion set; 0 guard false positives on 15.9 M real lines | 10 + 10 + 10 cases | small n; open gaps listed in docs/SECURITY.md |
| Runbook retrieval, held-out queries (hybrid embedding + TF-IDF, evaluated once) | recall@5 0.942, MRR 1.000, cut-off accuracy 0.960 | 25 queries (5 with no answer) | small n; three methods within 1-3 queries (docs/RAG.md) |
| DETECTIVE schema- and citation-valid on the first try (qwen3:8b) | 20/20 (re-run identical) | 20 dev bundles | [0.84, 1.00] Wilson (docs/RAG.md) |
| JUDGE fabrication detection / false reject (gemma3:4b; corrupted vs true claims) | 21/30 = 0.70 / 0/30 = 0.00 | 30 + 30 hand-made claims | [0.52, 0.83] / [0.00, 0.11] Wilson; same-family qwen3:4b 0.67, within noise (docs/GATE_W12.md) |
| End-to-end pipeline, 30 dev incidents (four roles, Week 12 gate) | valid after ≤ 2 retries: SCOUT 30/30, DETECTIVE 30/30, JUDGE 55/55 claims, SCRIBE 16/29 (below the 90% kill line → SCRIBE off); 29/30 DONE (1 fallback: laptop asleep); median 162 s per incident | 30 incidents | SCRIBE [0.38, 0.72]; others ≥ [0.89, 1.00] Wilson (docs/GATE_W12.md) |
| End-to-end pipeline as shipped, same 30 incidents (three roles, report built by code) | SCOUT 30/30, DETECTIVE 30/30, JUDGE 58/58; 30/30 DONE with a verified cause; median 86.5 s per incident | 30 incidents | ≥ [0.89, 1.00] Wilson (docs/GATE_W12.md) |
| Fault detection on the demo shop (window detector; 8 injected fault types × 5 runs) | 40/40 detected; 0 of 464 healthy 30 s windows flagged; time to detection median 17.7 s | 40 incidents, 3.9 h healthy traffic | false positives [0, 0.82%] per window Wilson (docs/BENCHMARK.md) |
| Root cause named first / within the top 3, held-out injected incidents (evaluated once, every answer checked by hand) | 9/24 = 0.38 / 16/24 = 0.67; category 5/24; median 146 s per incident | 24 test incidents | [0.21, 0.57] / [0.47, 0.82] Wilson (docs/BENCHMARK.md §5) |
| Same incidents without runbook retrieval / without JUDGE | 13/24 / 15/24 (no measurable benefit from retrieval, p = 0.125); without JUDGE identical | 24 test incidents | differences inside the noise; why: docs/ERROR_ANALYSIS.md |
| Ingest under load: 20 concurrent clients, 500-line batches, 5 min (4 API processes) | 2,508 lines/s accepted; p95 acknowledgement 148-190 ms (target < 200); 0 errors; 0 lost lines | 8 runs (7 in P0, 1 at the gate) | min-max over runs; throughput = the offered rate, saturation not measured (docs/PERFORMANCE.md) |
| Accepted lines lost under failures (worker kill, Redis restart / down / slow / full, Postgres restart, Postgres disk full) | 0 in every scenario; 0 duplicates | 7 scenarios, 50,000-400,000 lines each | — (exact counts; docs/RELIABILITY.md) |
| `make reproduce`: retrained final models vs reported test F1 | identical (largest difference 0.0) | 10 models, 3 runs (the third in a fresh clone, Week 16) | tolerance ±0.01 (docs/REPRODUCE.md, docs/checks/week16.txt) |
| Ingest throughput / p95 ack (single client, laptop, Week 2 baseline) | 4,888 lines/s / 71 ms | 1 client | — (docs/PERFORMANCE.md) |

## Limitations

The full list is in [docs/FINAL_REPORT.md §11](docs/FINAL_REPORT.md); in short:

- HDFS and BGL are old research datasets; on HDFS the near-perfect F1 mostly measures recognising known patterns (F1 0.88 [0.79, 0.96] on the 115 test sessions with a new pattern). Nothing was tested on production logs.
- The anomaly-detection methods are established, not novel.
- The language-model benchmarks are small; read results with their intervals.
- Root cause: one demo application, eight fault types, 24 held-out incidents; the right cause comes first in about 4 of 10, and neither runbook retrieval nor JUDGE improved that measurably. The fixes found by the error analysis were not evaluated.
- SCOUT misses its triage goal (macro-F1 0.650 vs 0.70); JUDGE misses changed numbers and cannot tell a cause from a symptom; SCRIBE failed its gate and is off.
- Analysis takes minutes per incident on CPU; one analysis worker; an incident whose worker crashed waits 30 minutes before it is retried.
- The load targets were met with little margin (worst p95 190 ms) on a 14-core laptop; processing runs at about half the tested ingest rate.
- Regex redaction is best-effort (7 documented gaps); 3 of 10 hand-written injection evasions change SCOUT's category.
- Single tenant; TLS needs a reverse proxy; no hosted deployment was tested.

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

## Documentation

| Read this | For |
|------|------|
| [docs/FINAL_REPORT.md](docs/FINAL_REPORT.md) | the whole project: results with intervals, claims and evidence, limits |
| [docs/DEPLOY.md](docs/DEPLOY.md) | running the production profile, upgrades, backups |
| [docs/MODEL_CARDS.md](docs/MODEL_CARDS.md), [docs/MODELS.md](docs/MODELS.md) | each model: use, evaluation, failure modes, licence |
| [docs/SECURITY.md](docs/SECURITY.md) | threat model, OWASP LLM Top 10 mapping, known gaps |
| [docs/DATA.md](docs/DATA.md) | datasets, licence terms, what is (not) redistributed |
| [docs/REPRODUCE.md](docs/REPRODUCE.md), [docs/TESTING.md](docs/TESTING.md) | rebuilding the results; coverage and test quality |
| [docs/PERFORMANCE.md](docs/PERFORMANCE.md), [docs/RELIABILITY.md](docs/RELIABILITY.md) | load tests; failure tests |
| [docs/BENCHMARK.md](docs/BENCHMARK.md), [docs/ERROR_ANALYSIS.md](docs/ERROR_ANALYSIS.md) | the root-cause benchmark and its misses |
| [docs/API.md](docs/API.md) | the HTTP API (OpenAPI in docs/openapi.json) |
| [docs/STATE.md](docs/STATE.md) | progress, decisions and risks, week by week |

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

Code: MIT (see `LICENSE`). Runbook texts in `runbooks/` are original writing, summarised in our own words from the official documentation each one links to, and are released under the same MIT licence. Third-party datasets and models keep their own licences (docs/DATA.md, docs/MODELS.md).
