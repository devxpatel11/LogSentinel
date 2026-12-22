# Model cards (Q2)

Short cards in the spirit of *Model Cards for Model Reporting* (Mitchell et al., 2019,
https://arxiv.org/abs/1810.03993): what each model is, what it is for, how it was evaluated, and
where it fails. Every number below is copied from a committed result file named on the card;
none was measured again for this page.

Shared facts for the three anomaly detectors:

* **Data**: LogHub HDFS_v1 (11,175,629 lines, 575,061 block sessions, 2.93% anomalous; labels from
  the dataset's `anomaly_label.csv`). Research logs from a 2008 Hadoop cluster, not production
  logs of any LogSentinel user (docs/DATA.md).
* **Split**: chronological 60/20/20 by session start (train 345,037 sessions, validation 115,017,
  test 115,007 with 1,679 anomalous). Hyperparameters and thresholds were chosen on validation;
  the test split was used once per final model (`reports/baselines/test_ledger.jsonl`, checked by
  `ml/evaluate.py --check-only`). 95% intervals: 1,000 bootstrap resamples of the test sessions.
* **Features**: one count per parser template per session (44 columns), drain3 templates.
* **Reproduction**: `make reproduce` retrains each card's model from its frozen configuration and
  seed and checks test F1 within +-0.01 of the ledger (docs/REPRODUCE.md).

## 1. Logistic regression (served decision model)

| | |
|---|---|
| Type | Supervised linear classifier on log1p(count) features, `class_weight="balanced"`, C = 1.0 (scikit-learn 1.9.1) |
| Role in LogSentinel | The **only decision model** in the running stack: its flag decides whether a session is anomalous (docs/FUSION.md: no fusion rule beat it) |
| Test result | F1 **0.995** [0.993, 0.997], precision 0.999, recall 0.992, PR-AUC 0.996 [0.992, 0.999]; TP 1,665 / FP 2 / FN 14 (docs/BASELINES.md) |
| Artefact | `models/registry/logreg/<version>/model.bin` (joblib) + `meta.json`; built by `ml/training/export_models.py`, SHA-256 checked before every load |
| Intended use | Flag HDFS-style block sessions whose template counts resemble labelled anomalies |
| Not for | Logs from other systems without retraining; deciding a root cause (it only says "unusual") |
| Caveats | HDFS has only 519 distinct training count vectors and 99.9% of test sessions repeat one, so the near-perfect score mostly measures recognising known patterns; on the 115 novel test sessions F1 drops to 0.88 [0.79, 0.96] (docs/BASELINES.md). Supervised: it can only learn anomaly types that were labelled |

## 2. MLP (PyTorch, 3 seeds)

| | |
|---|---|
| Type | Feed-forward network, one hidden layer of 128 units, dropout 0.1, Adam lr 0.001, BCE loss with pos_weight; early stopping on validation PR-AUC (patience 3) |
| Role | Comparison model (Week 6): does a neural network beat the linear model on the same features? It does not |
| Test result | F1 mean **0.9953** (seeds 0.9952 to 0.9955), PR-AUC 0.9997; the same 14 misses as logistic regression (docs/BASELINES.md, docs/NN.md) |
| Artefact | Weights in the MLflow run of each seed (`mlruns/`, not committed); not served |
| Caveats | Same data caveat as logistic regression; with near-identical results the simpler model is served |

## 3. LSTM next-template detector (DeepLog-style, 3 seeds)

| | |
|---|---|
| Type | 2-layer LSTM (embedding 32, hidden 64, 62,733 parameters) trained on **normal** sessions only to predict the next template from the last h = 10; a session is flagged when a true next template is not in the top g = 9 predictions (k = 1) (Du et al., DeepLog, CCS 2017) |
| Role in LogSentinel | Served as a **second score** stored next to the decision (evidence in incident bundles); it never decides (docs/FUSION.md) |
| Test result | F1 mean **0.714** (seeds 0.702 to 0.732; seed 0: 0.732 [0.717, 0.750]), PR-AUC 0.688; validation F1 0.904 (docs/LSTM.md) |
| Artefact | `models/lstm/HDFS_h10_seed<k>.pt` (state_dict, loaded with `weights_only=True`) |
| Intended use | Detect unusual *orderings* without labels, the property the count models lack |
| Caveats | 463 of its 466 test misses are 2-event truncated sessions (invisible without an end-of-session token); the chosen g sits one step before a recall cliff (g = 10 drops recall to 0.715), so it is fragile to drift; its false-positive rate rises from 0.14% (validation) to 0.37% (test), 2.6x, because rare-but-normal orderings are 2.6x more common in test than in training |

## 4. Runtime language-model roles

All run locally through Ollama (no hosted API, no paid key); settings in `configs/models.yaml`;
licences and what they allow in docs/MODELS.md. Each role's output is a JSON object validated
against a Pydantic schema (`app/schemas.py`); invalid output is retried at most twice, then the
orchestrator falls back to a deterministic summary. No role has tools or can execute anything.

| Role | Model (Ollama tag) | Licence | Job | Prompt files | Measured reliability (source) |
|---|---|---|---|---|---|
| SCOUT | `llama3.2:3b` | Llama 3.2 Community License | Triage: category, severity, whether the incident needs analysis | `app/llm/prompts/scout.md`, `scout_user.txt`, `scout_examples/` | Schema-valid 100% [89%, 100%] (J3); held-out macro-F1 0.650 [0.461, 0.743] (K4, below the 0.70 goal); 10/10 base injection cases resisted with the input guard (docs/SCOUT.md, docs/SECURITY.md) |
| DETECTIVE | `qwen3:8b` | Apache 2.0 | Up to 3 root-cause hypotheses, each citing bundle line ids and optionally a runbook | `app/llm/prompts/detective.md`, `detective_user.txt` | Schema- and citation-valid 20/20 BGL [0.84, 1.00] and 5/5 HDFS on the first attempt (L3, docs/RAG.md) |
| JUDGE | `gemma3:4b` | Gemma Terms of Use | Checks each hypothesis against the cited lines: supported / partial / unsupported | `app/llm/prompts/judge.md`, `judge_user.txt` | Detects 21/30 seeded fabrications = 0.70 [0.52, 0.83], false rejects 0/30 [0.00, 0.11] (M3, docs/GATE_W12.md); weak on changed numbers (2/6) |
| SCRIBE | `phi4-mini` | MIT | Writes the incident report | `app/llm/prompts/scribe.md`, `scribe_user.txt` | **Off by default**: its report passed all checks (fact check, 5 required sections, ≤ 250 words) on 16/29 = 0.55 [0.38, 0.72] incidents, below the pre-written 90% kill line, so the report is built by code (docs/GATE_W12.md; `SCRIBE_ENABLED=true` turns it back on) |
| Embeddings | `nomic-embed-text` | Apache 2.0 | 768-dimension vectors for runbook search (hybrid with TF-IDF) | — | Held-out hybrid retrieval recall@5 0.942, MRR 1.000 (L2, docs/RAG.md) |

Root-cause accuracy of the whole pipeline on injected faults is a property of the system, not of
one model: see docs/BENCHMARK.md (Week 13) and docs/FINAL_REPORT.md.
