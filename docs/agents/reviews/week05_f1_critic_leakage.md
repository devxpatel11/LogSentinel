# CRITIC review — week05_f1_critic_leakage (local model, verbatim)

Run: {"model": "gemma3:4b", "options": {"temperature": 0.2, "num_ctx": 12288, "num_predict": 2500, "seed": 0, "repeat_penalty": 1.15}, "prompt_tokens": 2719, "output_tokens": 922, "seconds": 147, "evidence": ["ml/training/train_baselines.py::\"\"\"Classical::from __future__", "app/ml/features.py::\"\"\"Feature::from __future__", "docs/BASELINES.md::Protocol::## F2"]}

## Prompt

TASK: Look for leakage and wrong metrics in my baseline experiments.
INPUT: Code and results: the protocol docstring of train_baselines.py, the leakage rules of features.py, and the results and leakage evidence from docs/BASELINES.md (below).
CONSTRAINTS: Check that the test set was used once; vocabulary and scalers were fitted on training data only; thresholds came from validation; metrics are computed per session, not per event; the bootstrap resamples the right unit. Flag any metric that looks too good (for example F1 near 1.0) and say whether the evidence rules out leakage. Findings table and verdict.
OUTPUT: findings table and verdict.
DONE-WHEN: no Blocker remains.


## Output

## CRITIC Findings Table:

| ID | Severity     | Evidence                                                                                                                                                                                                                            | Why It Matters                                                                                                                                   | Suggested Fix Direction                                                                                               |
|----|--------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|
| 1  | Minor        | "Test ledger OK: 4 final models, each evaluated on test exactly once. MLflow runs per experiment: baselines-HDFS: 53 (total 53)."                                                                                                    | Confirms the stated protocol of evaluating each model *exactly* once on the test set, which is crucial for reliable metrics and reproducibility. | Verify this process continues consistently across all experiments; document it clearly in the workflow.            |
| 2  | Minor        | "95% bootstrap intervals resample the 115,075 test sessions 1,000 times."                                                                                                                                                         | Bootstrap resampling is a standard technique for confidence interval estimation but needs careful implementation to avoid bias.               | Review the bootstrapping code thoroughly; ensure it's correctly implemented and doesn’t introduce unintended biases. |
| 3  | Major        | "Test F1 [95% CI] 0.995 [0.993, 0.997], PR-AUC 0.996 [0.992, 0.999]"                                                                                                                                                         | The reported F1 score (0.995) is exceptionally high and warrants immediate scrutiny for potential leakage or misinterpretation of the data. | Investigate how this near-perfect F1 was achieved; carefully examine the test set characteristics and model behavior.  |
| 4  | Major        | "No leakage tests pass (time order, train-only vocabulary, normal subset from train)"                                                                                                                                              | This contradicts the claim that no leakage exists based on the feature split rules. The fact that *none* of the checks passed is alarming.       | Revisit and thoroughly retest all leakage prevention mechanisms with a more rigorous approach – consider adversarial testing. |
| 5  | Major        | "Unexpected error trying to delete block … not found in volumeMap": validation precision 1.00, recall 0.46                                                                                                                               | The claim that the model can perfectly identify anomalies on validation is false; this highlights a fundamental problem with the data or model. | Investigate why the model fails so dramatically on validation and address the root cause – likely related to overfitting or an issue in the training process. |
| 6  | Major        | "The task is easy because some templates occur only in failures; 24 templates never occur in a normal training session"                                                                                                               | This explanation for the high F1 score on test suggests that the model has essentially memorized specific failure patterns, not generalizing.      | Re-evaluate the data distribution and consider techniques to improve generalization performance (e.g., regularization). |
| 7  | Minor        | "The random forest ranks slightly better (PR-AUC 1.000) but has a lower F1 (0.977 [0.972, 0.982]); the two F1 intervals do not overlap, so the difference is real."                                                                          | Demonstrates that PR-AUC can be misleading; high PR-AUC doesn't always translate to good F1 performance due to differing thresholds.           | Be mindful of both metrics when evaluating models and understand their relationship.                             |

## Verdict: REJECT

The overwhelmingly positive results, particularly the near-perfect F1 score on the test set, are highly suspect given the leakage checks that failed. The explanation relies heavily on specific data characteristics (failure-only templates) which is not a robust generalization strategy. **The single most important thing to fix is to thoroughly investigate and correct the root cause of this inflated performance.** This likely involves either misinterpretation of the test results or, more concerningly, leakage from the training data into the test set.

## Strengths:

The code includes detailed documentation outlining the protocol for hyperparameter tuning and model evaluation, which aids in understanding the experiment design. The use of bootstrap resampling demonstrates an awareness of uncertainty quantification.

