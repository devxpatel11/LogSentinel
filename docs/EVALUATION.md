# Evaluation fundamentals (F0)

Written by Claude on the owner's instruction (the owner delegated the L0 write-up). The owner
still has to do the Explain-Back and the MENTOR quiz, which only count if done unaided.

## Why "always normal" looks excellent and is useless

On HDFS, 16,838 of 575,061 block sessions are anomalous, a rate of **2.93%** (E1). The test split
(the last 20% of sessions by start time) is cleaner still: 1,679 of 115,007 sessions, or **1.46%**.

Take a detector that never raises an alert. On the test split it is correct for every normal
session and wrong for every anomaly:

- accuracy = 113,328 / 115,007 = **98.54%**
- recall = 0 / 1,679 = **0%**: it finds no anomalies at all
- precision is undefined (no alerts), and F1 = 0

Accuracy rewards the model for the majority class, and here the majority is 98.5% of the data. An
operator would see a green dashboard while every failing block goes unnoticed. In practice even a
useful model can lose to this baseline on accuracy: a detector that catches 90% of anomalies
(1,511 of 1,679) with 2,000 false alarms has a *lower* accuracy (98.11%) than the silent one, yet
it finds 1,511 incidents the silent one misses. So accuracy is not
reported anywhere in LogSentinel.

## What is reported instead

All metrics are per **session**: one label and one score per block (HDFS) or window (BGL), never
per log line. Long sessions would otherwise dominate.

| Metric | Question it answers for an operator |
|---|---|
| Recall | Of the real incidents, what share did we alert on? A miss is an outage nobody saw. |
| Precision | Of the alerts we raised, what share were real? Low precision means alert fatigue: people stop reading alerts. |
| F1 | Harmonic mean of the two. It is high only if both are, so it cannot be gamed by one side. |
| PR-AUC (average precision) | Quality of the *ranking* over all thresholds. A random scorer gets PR-AUC equal to the anomaly rate (1.46% on HDFS test), so that value is the reference line in every table. |
| Confusion matrix | The raw TP / FP / FN / TN counts behind the ratios, so a reader can recompute them. |

**PR-AUC rather than ROC-AUC.** ROC plots recall against the false-positive *rate*
FP / (FP + TN). With 113,000 normal sessions, 1,000 false alarms is still a false-positive rate
under 1%, so the ROC curve looks nearly perfect while precision is poor. Precision uses FP
directly against TP, so the PR curve exposes the alert flood. ROC-AUC is also unchanged by class
balance, while PR-AUC drops as anomalies get rarer, which matches the operator's experience.

**Thresholds.** A model outputs a score; an alert needs a cut-off. The threshold is chosen on the
**validation** split (the one that maximises F1 there) and then frozen. The test split sees it
exactly once (enforced by the test ledger, `app/ml/tracking.py`). Choosing it on test would tune
the model to the exam.

**Uncertainty.** With only 1,679 anomalous test sessions, a 0.01 F1 difference can be noise. Every
test F1 and PR-AUC comes with a 95% bootstrap interval: resample the test *sessions* with
replacement 1,000 times, recompute the metric with the frozen threshold, and take the 2.5th and
97.5th percentiles.

## Why the split is by time, not random

Logs are a time series: templates, workloads and failure types drift. A random split puts sessions
from the same minute, often caused by the same incident, in both train and test, so the model is
tested on near-copies of its training data and looks better than it will be in production. The
chronological 60/20/20 split (train before validation before test, `app/ml/features.py`) mimics
deployment: train on the past, predict the future. It already shows drift: the anomaly rate is
3.23% in train and 3.48% in validation, then falls to 1.46% in test, and 13 validation events use a
template the training period never saw (mapped to UNK).

## Bias, variance and regularisation in one paragraph

A model that is too simple misses real structure. Its training and validation scores are both low:
this is high bias, or underfitting. A model that is too flexible memorises training sessions, so
its training score is high but its validation score is lower: this is high variance, or
overfitting. Regularisation (for example a smaller `C` in logistic regression or a shallower tree
in a random forest) limits flexibility and trades a little bias for less variance. The F4
experiment (`docs/BASELINES.md`) measures where that trade-off lands on these data.
