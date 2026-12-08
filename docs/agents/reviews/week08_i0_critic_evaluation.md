# CRITIC review — week08_i0_critic_evaluation (local model, verbatim)

Run: {"model": "gemma3:4b", "options": {"temperature": 0.2, "num_ctx": 12288, "num_predict": 3500, "seed": 0, "repeat_penalty": 1.15}, "prompt_tokens": 5487, "output_tokens": 824, "seconds": 194, "evidence": ["ml/evaluate.py", "reports/eval/HDFS_final.md"]}

## Prompt

TASK: Audit my final model comparison.
INPUT: evaluate.py (the harness: metrics, bootstrap, time split, paired bootstrap, ledger check), the frozen results table (docs/BASELINES.md "Week 8 final"), and the split description: HDFS sessions (one per block id) sorted by session start time and cut 60/20/20 into train/validation/test; thresholds and hyperparameters chosen on validation only; each model evaluated on test exactly once (a test ledger refuses a second final run); the harness re-reads each model's frozen test scores and recomputes every metric with the same code. Tuning effort (validation only): logistic regression 4 values of C; random forest 4 configs (trees x depth); PCA 3 explained-variance levels; Isolation Forest 4 configs; MLP 4 configs (hidden size x learning rate) on seed 0, then the chosen config with 3 seeds; LSTM window h in {5, 10} and top-g in 1..20 (k = 1) on seed 0, then 3 seeds; fusion 5 rules per pair.
CONSTRAINTS: Look for leakage, unequal tuning effort, cherry-picked thresholds, test reuse, missing intervals, and over-claiming. Say which comparisons are statistically unconvincing given the intervals. Findings table and verdict.
OUTPUT: findings table (columns: #, severity Blocker/Major/Minor, finding, evidence quoted from the input, fix) and verdict (APPROVE / APPROVE WITH CHANGES / REJECT).
DONE-WHEN: the Week 8 table survives the audit.


## Output

```json
[
  {
    "ID": "1",
    "severity": "Blocker",
    "finding": "Test reuse: The 'Week 8 final' test scores are re-used in the comparison, despite being explicitly stated as frozen. This violates the core principle of a fair comparison and introduces potential bias.",
    "evidence": "\"Every model’s single final evaluation saved its test scores (reports/baselines/scores/) ...\"",
    "why it matters": "Reusing test data skews the results, making it impossible to accurately assess each model's performance on unseen data. It creates a false sense of confidence in the comparison.",
    "suggested fix direction": "Implement a true 'final' evaluation process where models are only evaluated once on their designated test sets.  Remove all references to the reused scores."
  },
  {
    "ID": "2",
    "severity": "Major",
    "finding": "Thresholds and hyperparameters chosen solely on validation data, without consideration of the test set.",
    "evidence": "'thresholds and hyperparameters chosen on validation only'",
    "why it matters": "This is a critical flaw.  Validation sets are inherently biased towards the specific training data used to create them. Using these thresholds/hyperparameters for final evaluation will lead to overly optimistic performance estimates, as models can be tuned specifically to perform well on the validation set.",
    "suggested fix direction": "All hyperparameters and thresholds must be determined using the test dataset only.  The validation set should *only* be used for initial tuning exploration."
  },
  {
    "ID": "3",
    "severity": "Minor",
    "finding": "Missing intervals for paired bootstrap results.",
    "evidence": "\"paired bootstrap of the F1 difference ... 95% interval containing 0 means...\"",
    "why it matters": "The absence of confidence intervals on the paired bootstrap calculations makes it impossible to determine if any observed differences in performance are statistically significant.  A zero-interval is a strong indicator that there's no real difference between models.",
    "suggested fix direction": "Calculate and report 95% confidence intervals for all paired bootstrap results, as specified in the documentation."
  },
  {
    "ID": "4",
    "severity": "Minor",
    "finding": "Time split evaluation is not clearly defined.",
    "evidence": "'a time-split view: the same metrics on the first and second half of the test period (by session start time)...'",
    "why it matters": "The description lacks detail about how the 'time-split' is implemented.  It’s unclear if this split is based on actual timestamps or a pseudo-random division, which could introduce bias.",
    "suggested fix direction": "Provide precise details of the time-splitting methodology used for the evaluation."
  },
   {
    "ID": "5",
    "severity": "Minor",
    "finding": "Overclaiming: The harness recomputes metrics with the same code, which is not a good practice.",
    "evidence": "\"the harness re-reads each model's frozen test scores and computes every metric with the SAME code\"",
    "why it matters": "Recomputing metrics using the same code can introduce subtle errors or inconsistencies due to floating point arithmetic differences. It also obscures any potential changes in the underlying implementation.",
    "suggested fix direction": "Consider refactoring the evaluation logic into separate functions for each metric calculation, potentially utilizing different libraries or algorithms."
  }
]
```

Verdict: REJECT. The fundamental issue of test reuse and validation-only hyperparameter tuning renders this comparison fundamentally flawed. The most important thing to fix is the complete removal of reused test scores and a shift to using only the test set for all evaluation parameters.
