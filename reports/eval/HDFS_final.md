Test split: 115,007 sessions (1,679 anomalous); random-guess PR-AUC 0.0146. Test period split at 2008-11-11T09:23:23+00:00 into a first half (56,940 sessions, 874 anomalous) and a second half (58,067 sessions, 805 anomalous).

| Model | Type | Precision | Recall | F1 [95% CI] | PR-AUC [95% CI] | F1 1st half | F1 2nd half | TP / FP / FN |
|---|---|---:|---:|---|---|---:|---:|---|
| Logistic regression | supervised, counts | 0.999 | 0.992 | **0.995** [0.993, 0.997] | 0.996 [0.992, 0.999] | 0.993 | 0.998 | 1665 / 2 / 14 |
| Random forest | supervised, counts | 0.956 | 1.000 | **0.977** [0.972, 0.982] | 1.000 [1.000, 1.000] | 0.957 | 1.000 | 1679 / 78 / 0 |
| PCA reconstruction | unsupervised, counts | 0.774 | 1.000 | **0.872** [0.861, 0.883] | 0.934 [0.926, 0.942] | 0.788 | 0.987 | 1679 / 491 / 0 |
| Isolation Forest | unsupervised, counts | 0.135 | 0.249 | **0.175** [0.160, 0.190] | 0.073 [0.062, 0.085] | 0.188 | 0.143 | 418 / 2676 / 1261 |
| MLP seed 0 | supervised, counts | 0.999 | 0.992 | **0.995** [0.993, 0.998] | 1.000 [0.999, 1.000] | 0.993 | 0.998 | 1665 / 2 / 14 |
| MLP seed 1 | supervised, counts | 0.999 | 0.992 | **0.996** [0.993, 0.998] | 1.000 [0.999, 1.000] | 0.993 | 0.998 | 1665 / 1 / 14 |
| MLP seed 2 | supervised, counts | 0.999 | 0.992 | **0.995** [0.993, 0.998] | 1.000 [0.999, 1.000] | 0.993 | 0.998 | 1665 / 2 / 14 |
| LSTM seed 0 | unsupervised, sequence | 0.742 | 0.722 | **0.732** [0.716, 0.750] | 0.690 [0.670, 0.711] | 0.723 | 0.744 | 1213 / 422 / 466 |
| LSTM seed 1 | unsupervised, sequence | 0.682 | 0.724 | **0.702** [0.684, 0.719] | 0.682 [0.659, 0.703] | 0.653 | 0.773 | 1216 / 567 / 463 |
| LSTM seed 2 | unsupervised, sequence | 0.692 | 0.724 | **0.708** [0.689, 0.724] | 0.693 [0.671, 0.715] | 0.658 | 0.778 | 1216 / 542 / 463 |
| Fusion LR + LSTM | fusion (I1) | 0.951 | 0.996 | **0.973** [0.967, 0.978] | 0.996 [0.993, 0.998] | 0.979 | 0.966 | 1672 / 87 / 7 |
| Fusion PCA + LSTM | fusion (I1) | 0.756 | 1.000 | **0.861** [0.849, 0.873] | 0.868 [0.854, 0.881] | 0.776 | 0.977 | 1679 / 542 / 0 |

Paired bootstrap of the F1 difference (same 1,000 resamples for both models):

| Comparison | F1 difference | 95% CI | Statistically convincing? |
|---|---:|---|---|
| Logistic regression - MLP seed 0 | +0.0000 | [+0.0000, +0.0000] | no (interval contains 0) |
| Logistic regression - Random forest | +0.0179 | [+0.0127, +0.0231] | yes |
| PCA reconstruction - LSTM seed 0 | +0.1404 | [+0.1241, +0.1552] | yes |
| Fusion PCA + LSTM - PCA reconstruction | -0.0114 | [-0.0146, -0.0082] | yes |
| Fusion LR + LSTM - Logistic regression | -0.0226 | [-0.0283, -0.0173] | yes |
