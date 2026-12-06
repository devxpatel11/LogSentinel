# CRITIC review — week06_g3_critic_fairness (local model, verbatim)

Run: {"model": "gemma3:4b", "options": {"temperature": 0.2, "num_ctx": 12288, "num_predict": 2500, "seed": 0, "repeat_penalty": 1.15}, "prompt_tokens": 2508, "output_tokens": 682, "seconds": 117, "evidence": ["ml/training/train_baselines.py::\"\"\"Classical::from __future__", "ml/training/train_mlp.py::\"\"\"MLP::from __future__", "docs/BASELINES.md::<!-- AUTO:START::<!-- AUTO:END", "docs/BASELINES.md::## G3::## Datasets"]}

## Prompt

TASK: Check whether my neural-network versus baseline comparison is fair.
INPUT: Results table, tuning effort per model, data-handling code: the protocol docstrings of train_baselines.py and train_mlp.py, the comparison table and the G3 section of docs/BASELINES.md (below).
CONSTRAINTS: Check equal tuning budgets, identical splits, the same threshold method, seeds and intervals, and hidden advantages (for example validation data used in training). Findings table and verdict.
OUTPUT: findings table and verdict.
DONE-WHEN: no Blocker remains.


## Output

```json
[
  {
    "ID": "1",
    "severity": "Minor",
    "evidence": "python ml/training/train_baselines.py --dataset HDFS                 # tune + final (once)\npython ml/training/train_baselines.py --dataset HDFS --reproduce     # re-run best configs\nProtocol (the same for every model, so the comparison is fair): ... 1. every hyperparameter config is fitted on TRAIN and scored on VALIDATION only...",
    "why it matters": "The documentation states that validation metrics are used to select the best configuration but doesn't explicitly state if the test set is also used during training or tuning.",
    "suggested fix direction": "Add a clarification in the protocol document stating whether the test set is utilized for any part of the model selection process."
  },
  {
    "ID": "2",
    "severity": "Minor",
    "evidence": "The MLP uses validation PR-AUC for early stopping (choosing the epoch), a mild extra use of validation that the baselines do not get; the test split is still untouched until the single final evaluation.",
    "why it matters": "While technically permissible given the protocol, this introduces an asymmetry. The MLP has access to its validation data during training epochs which the baselines don't have. This could lead to a slightly biased comparison if the MLP’s early stopping mechanism is particularly sensitive to the validation PR-AUC.",
    "suggested fix direction": "Explicitly acknowledge and discuss this difference in protocol usage within the G3 section of `docs/BASELINES.md`.  Quantify the impact, if possible."
  },
  {
    "ID": "3",
    "severity": "Minor",
    "evidence": "Loss: BCEWithLogitsLoss with pos_weight = negatives / positives (class imbalance). Sparse rows are densified per batch.",
    "why it matters": "The use of `pos_weight` to address class imbalance is a reasonable choice, but the documentation doesn't fully explain its impact on the results. The dense representation introduced during training could introduce subtle biases that aren’t immediately apparent.",
    "suggested fix direction": "Add a brief explanation in the MLP protocol about how `pos_weight` was chosen and what effect it is expected to have, as well as mentioning the dense row conversion."
  },
  {
    "ID": "4",
    "severity": "Minor",
    "evidence": "The seed spread is tiny (0.0003), so this is not bad luck.",
    "why it matters": "This highlights a potential weakness in the experimental design – very little variation between seeds means that any observed differences are likely due to random fluctuations rather than model performance.",
    "suggested fix direction": "Suggest increasing the number of seed runs for each model, especially the MLP, to obtain more robust results."
  }
]
```

Verdict: **APPROVE WITH CHANGES**

The most important thing to fix is **2**, acknowledging and discussing the asymmetry introduced by using validation PR-AUC for early stopping in the MLP.
