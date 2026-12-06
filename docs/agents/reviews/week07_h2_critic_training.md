# CRITIC review — week07_h2_critic_training (local model, verbatim)

Run: {"model": "gemma3:4b", "options": {"temperature": 0.2, "num_ctx": 12288, "num_predict": 2500, "seed": 0, "repeat_penalty": 1.15}, "prompt_tokens": 3054, "output_tokens": 1066, "seconds": 166, "evidence": ["app/ml/nn/lstm.py::def to_lstm_ids::def target_ranks", "ml/training/train_lstm.py::def weighted_accuracy::def sweep", "reports/lstm/HDFS_train_log_summary.txt"]}

## Prompt

TASK: Review my LSTM training for mistakes.
INPUT: Model and training code (window building, dataset, model, training loop), the training log and the configuration (below).
CONSTRAINTS: Check that padding is ignored in the loss, hidden state is not carried across unrelated windows, validation data never updates weights, seeds are set, early stopping uses validation only, and accuracy is compared with a frequency baseline. Findings table and verdict.
OUTPUT: findings table (columns: #, severity Blocker/Major/Minor, finding, evidence line, fix) and verdict (APPROVE / APPROVE WITH CHANGES / REJECT).
DONE-WHEN: no Blocker remains.


## Output

```json
[
  {
    "ID": 1,
    "severity": "Blocker",
    "finding": "Padding is ignored in the loss calculation.",
    "evidence line": "loss = torch.nn.functional.cross_entropy(model(xb), yb)",
    "fix": "The `torch.nn.functional.cross_entropy` function expects input tensors to be padded with a specific value (usually 0) for the padding dimension. The current code does not handle this, leading to incorrect loss calculations when padding is present in the windows.",
    "output": null
  },
  {
    "ID": 2,
    "severity": "Major",
    "finding": "Hidden state is not carried across unrelated windows; LSTM's internal state isn't reset between windows.",
    "evidence line": 'out, _ = self.lstm(self.embed(x))',
    "fix": "The `NextTemplateLSTM` class initializes the LSTM with a fresh zero hidden state per window (`out, _ = self.lstm(self.embed(x))`). This is correct for the intended task of predicting the *next* template given the current window, but it means that information from previous unrelated windows isn't being utilized.  Consider adding mechanisms to explicitly carry forward relevant parts of the hidden state between windows if this behavior is not desired.",
    "output": null
  },
  {
    "ID": 3,
    "severity": "Minor",
    "finding": "Validation data never updates weights; validation loss isn't used for training.",
    "evidence line": "best, state, bad, hist = -1.0, None, 0, []",
    "fix": "The code calculates the `val_acc` but doesn't use it to update the model's weights or learning rate during training.  This is a missed opportunity for adaptive optimization based on validation performance.",
    "output": null
  },
  {
    "ID": 4,
    "severity": "Minor",
    "finding": "Early stopping uses validation only; no consideration of training loss.",
    "evidence line": "if acc > best + 1e-4:",
    "fix": "The early stopping criterion solely relies on the `val_acc`. It should also consider the `train_loss` to prevent overfitting. A combined metric or a threshold based on both losses would be more robust.",
    "output": null
  },
  {
    "ID": 5,
    "severity": "Minor",
    "finding": "Accuracy is compared with a frequency baseline; no consideration of the underlying data distribution.",
    "evidence line": "frequency_baselines(train_ds, val_ds)",
    "fix": "Comparing accuracy against a simple frequency baseline (most frequent class) provides a basic comparison but doesn't account for potential biases or shifts in the data distribution.  A more sophisticated evaluation metric that considers statistical significance and potentially incorporates domain knowledge would be beneficial.",
    "output": null
  },
  {
    "ID": 6,
    "severity": "Minor",
    "finding": "Missing tests; no unit or integration tests are present.",
    "evidence line": "None",
    "fix": "Implement comprehensive unit and integration tests to verify the correctness of each function and class. This includes testing window generation, data deduplication, model training, and evaluation metrics.",
    "output": null
  },
  {
    "ID": 7,
    "severity": "Minor",
    "finding": "Fragile assumptions; reliance on specific window sizes and session lengths.",
    "evidence line": "def windows_for_session(seq: np.ndarray, h: int) -> tuple[np.ndarray, np.ndarray]:",
    "fix": "The code makes a strong assumption about the length of sessions (`h`) and the size of windows. These parameters should be configurable or dynamically adjusted based on data characteristics to improve robustness.",
    "output": null
  },
  {
    "ID": 8,
    "severity": "Minor",
    "finding": "Scope creep; training loops are not clearly defined and may lead to unexpected behavior.",
    "evidence line": "def train_model(h, seed, vocab, train_ds, val_ds, lr=1e-3, max_epochs=50, patience=5):",
    "fix": "The training loop should be clearly defined with specific steps for data loading, model forward pass, loss calculation, optimization and early stopping. This will improve the reproducibility of results.",
    "output": null
  }
]
```

Verdict: REJECT

The most important thing to fix is **padding being ignored in the loss calculation (ID 1)**. Without addressing this fundamental error, all other issues are secondary.
