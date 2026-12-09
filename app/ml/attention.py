"""Scaled dot-product attention in NumPy (J1, self-written; Vaswani et al. 2017, eq. 1).

    attention(Q, K, V) = softmax(Q K^T / sqrt(d)) V

Shapes: Q (n, d) = n queries; K (m, d) = m keys; V (m, dv) = one value per key. The score matrix
Q K^T is (n, m): row i says how well query i matches every key. Softmax over each row turns the
scores into weights that sum to 1, and the output row i is the weighted average of the values.

* Why divide by sqrt(d): a dot product of two random d-dimensional vectors with unit-variance
  entries has variance d. Large scores push softmax into a near one-hot regime where gradients
  vanish; dividing by sqrt(d) brings the variance back to 1.
* Stability: softmax(x) = softmax(x - max(x)), so the row maximum is subtracted before exp().
  exp(1000) overflows to inf; exp(0) cannot.
* Mask: a boolean (n, m) array, True = "may attend" (any other dtype is refused). Masked
  scores become -inf, so exp() gives 0 and the remaining weights still sum to 1. The causal
  mask (lower triangle) stops position i from looking at positions after i: what a text
  generator must obey, since the future token is what it is predicting.
"""

from __future__ import annotations

import numpy as np


def softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    """Numerically stable softmax. A row that is entirely -inf gives all-zero weights (not NaN)."""
    m = np.max(x, axis=axis, keepdims=True)
    m = np.where(np.isfinite(m), m, 0.0)  # all -inf row: keep exp(-inf) = 0 instead of nan
    e = np.exp(x - m)
    s = np.sum(e, axis=axis, keepdims=True)
    return np.divide(e, s, out=np.zeros_like(e), where=s > 0)


def causal_mask(n: int, m: int | None = None) -> np.ndarray:
    """(n, m) boolean mask: query i may attend to keys 0..i (self-attention when m == n)."""
    return np.tril(np.ones((n, n if m is None else m), dtype=bool))


def attention(
    q: np.ndarray, k: np.ndarray, v: np.ndarray, mask: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Return (output (n, dv), weights (n, m))."""
    q, k, v = np.asarray(q, float), np.asarray(k, float), np.asarray(v, float)
    if q.ndim != 2 or k.ndim != 2 or v.ndim != 2:
        raise ValueError("Q, K, V must be 2-D: (n, d), (m, d), (m, dv)")
    if q.shape[1] != k.shape[1]:
        raise ValueError(f"Q and K need the same width d, got {q.shape[1]} and {k.shape[1]}")
    if k.shape[0] != v.shape[0]:
        raise ValueError(f"K and V need one row per key, got {k.shape[0]} and {v.shape[0]}")
    scores = q @ k.T / np.sqrt(q.shape[1])  # (n, m)
    if mask is not None:
        mask = np.asarray(mask)
        if mask.dtype != bool:
            # A float mask is ambiguous: PyTorch's float attn_mask is ADDITIVE (0 = attend,
            # -inf = block), and casting it to bool would turn -inf into True = attend.
            raise TypeError(f"mask must be boolean (True = may attend), got dtype {mask.dtype}")
        if mask.shape != scores.shape:
            raise ValueError(f"mask shape {mask.shape} != scores shape {scores.shape}")
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores, axis=-1)
    return weights @ v, weights
