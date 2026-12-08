# Score fusion (I1)

**Decision: no fusion. The worker decides with logistic regression alone; the LSTM score is
stored next to it as secondary evidence (`anomaly_scores`, model `lstm`) but never changes the
decision.** Reason: on validation no fusion rule beat logistic regression, and on test both fused
rules were measurably worse than the single model they were built from.

Code: [app/ml/fusion.py](../app/ml/fusion.py) (pure functions, 8 unit tests in
[tests/test_fusion.py](../tests/test_fusion.py)); experiment: `python ml/training/fuse_scores.py
--dataset HDFS [--final]`; numbers: `reports/fusion/HDFS_fusion_final.json`.

## 1. Why the scores need normalising first

The models speak different units. Logistic regression gives a probability (0..1, threshold
0.734), PCA a squared reconstruction error (unbounded), the LSTM the worst rank of a true next
event (1..vocab, threshold 10). Averaging 0.9 with 37 means nothing. Each score is mapped
through the **empirical CDF of its own validation scores** (rank normalisation): `u = fraction of
validation sessions with a score <= s`, in [0, 1]. It needs no labels, is monotone (it keeps each
model's ranking) and is robust to outliers (min-max is not: one huge PCA error squashes the rest).
The CDFs are fitted on validation and frozen; test scores only pass through them.

## 2. The three rules (all deterministic)

| Rule | Fused score | Decision |
|---|---|---|
| OR | `max(fire_a + u_a, fire_b + u_b)` | fused >= 1.0, i.e. either model's own threshold fires |
| max | `max(u_a, u_b)` | fused >= cut-off chosen on validation |
| weighted | `w * u_a + (1 - w) * u_b`, `w` in {0.25, 0.5, 0.75} | fused >= cut-off chosen on validation |

Why a rule and not an LLM: the decision is numeric, must be reproducible bit for bit, testable
with known inputs, and cost microseconds. An LLM adds latency, non-determinism and no
information the two numbers do not already carry.

## 3. Pairs and selection protocol (fixed before looking at results)

* Pair 1: logistic regression (best supervised) + LSTM seed 0.
* Pair 2: PCA (best label-free) + LSTM seed 0 — the fully unsupervised option.
* Choose the rule with the highest **validation** F1 (ties: PR-AUC, then the simpler rule).
* Keep fusion only if it beats the better single model on validation; evaluate the chosen rule
  on test **once** (ledger entries `fusion_logreg_lstm`, `fusion_pca_lstm`).

## 4. Validation results (HDFS, 115,017 sessions, 4,001 anomalous)

| Pair | OR | max | weighted 0.25 | weighted 0.5 | weighted 0.75 | Better single |
|---|---:|---:|---:|---:|---:|---:|
| LR + LSTM | 0.980 | 0.980 | 0.930 | 0.929 | **0.991** | **LR 0.9995** |
| PCA + LSTM | 0.944 | 0.944 | 0.935 | 0.934 | **0.9552** | PCA 0.9551 |

(F1 on validation. LSTM alone: 0.922.)

Error overlap on validation explains it:

| | anomalies missed | false alarms | false alarms shared with LSTM | Spearman ρ with LSTM |
|---|---:|---:|---:|---:|
| Logistic regression | 0 | 4 | 3 | 0.03 |
| PCA | 0 | 376 | 58 | 0.16 |
| LSTM | 439 | 160 | — | — |

Logistic regression and PCA already catch **every** validation anomaly, so the LSTM cannot add
recall; it can only add false alarms or, at best, veto some. For LR there is almost nothing to
veto (4 false alarms). For PCA the weighted rule removed a few false alarms on validation, a gain
of 0.0001 F1 — inside the noise of choosing a cut-off on the same data.

## 5. Test (evaluated once each)

| Model | Test F1 [95% CI] | Precision | Recall | PR-AUC |
|---|---|---:|---:|---:|
| Logistic regression | **0.995** [0.993, 0.997] | 0.999 | 0.992 | 0.996 |
| Fusion LR + LSTM (weighted 0.75) | 0.973 [0.967, 0.978] | 0.951 | 0.996 | 0.996 |
| PCA | 0.872 [0.861, 0.883] | 0.774 | 1.000 | 0.934 |
| Fusion PCA + LSTM (weighted 0.75) | 0.861 [0.849, 0.872] | 0.756 | 1.000 | 0.868 |

Paired bootstrap of the F1 difference (same 1,000 resampled test sets, `ml/evaluate.py --final`):
fusion LR+LSTM − LR = **−0.023** [−0.028, −0.017]; fusion PCA+LSTM − PCA = **−0.011**
[−0.015, −0.008]. Both intervals exclude 0: fusion is convincingly **worse** on test. The LSTM's
test F1 (0.73) dropped far more than the count models' between validation and test
([docs/LSTM.md](LSTM.md) §2.10: short truncated sessions and ordering drift), so a weight tuned on
validation trusts it too much on test.

## 6. When fusion is not worth it (the lesson)

1. **One model is already near the ceiling** — nothing left for the second to add.
2. **The second model's errors are not complementary** — here the LSTM only misses what the
   others catch, so it can add false alarms, not detections.
3. **The weight is fitted on the same validation data that picks the threshold** — a 0.0001 gain
   is overfitting, not signal. Pre-register a minimum gain (we required "beats", which was too
   weak; a future rule: the paired-bootstrap interval on validation must exclude 0).
4. **The models drift differently** — a fixed weight assumes both stay as good as on validation.

## 7. What is served

| Model | Version | Role | Threshold |
|---|---|---|---|
| `logreg` | 1 | decision (`DECISION_MODEL=logreg`) | 0.7340 (validation-chosen) |
| `lstm` | 1 | secondary evidence: its rank shows *which* event was surprising | worst rank >= 10 |

Revisit fusion if a future dataset has no labels (then PCA + LSTM is the only option, and the
rule above is ready) or if the LSTM's recall on long sessions improves.
