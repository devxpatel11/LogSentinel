"""G1: TESTER's five tests for the NumPy MLP, plus shapes of the gradients.

Rejection condition: gradient check above 1e-4 (investigate kinks first) or the 10-sample overfit
test fails (backward pass or update is wrong).
"""

from __future__ import annotations

import math

import numpy as np
from sklearn.datasets import make_moons

from app.ml.nn.numpy_mlp import NumpyMLP, gradient_check


def balanced(n: int = 64, d: int = 5, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, d))
    y = np.array([0.0, 1.0] * (n // 2))
    return X, y


def test_initial_loss_near_log2() -> None:
    X, y = balanced()
    model = NumpyMLP.init(5, 16, seed=1)
    assert abs(model.loss(X, y) - math.log(2)) < 0.01


def test_gradient_check_passes() -> None:
    X, y = balanced(n=8, d=4, seed=3)
    model = NumpyMLP.init(4, 6, seed=3, out_scale=0.5)  # larger output weights: non-trivial grads
    result = gradient_check(model, X, y)
    assert result["max"] < 1e-5, result


def test_loss_falls_within_100_steps() -> None:
    X, y = make_moons(n_samples=200, noise=0.1, random_state=0)
    model = NumpyMLP.init(2, 16, seed=0)
    losses = model.fit(X, y.astype(float), steps=100, lr=0.5)
    assert losses[-1] < 0.8 * losses[0]


def test_overfits_ten_samples() -> None:
    X, y = balanced(n=10, d=3, seed=5)
    model = NumpyMLP.init(3, 32, seed=5)
    losses = model.fit(X, y, steps=3000, lr=0.5)
    assert losses[-1] < 0.02


def test_shapes() -> None:
    X, y = balanced(n=12, d=7)
    model = NumpyMLP.init(7, 9)
    assert model.forward(X).shape == (12, 1)
    assert model.predict_proba(X).shape == (12,)
    model.loss(X, y)
    grads = model.backward(y)
    for name, g in grads.items():
        assert g.shape == getattr(model, name).shape, name


def test_two_moons_accuracy() -> None:
    X, y = make_moons(n_samples=400, noise=0.15, random_state=1)
    model = NumpyMLP.init(2, 32, seed=0)
    model.fit(X, y.astype(float), steps=3000, lr=0.5)
    assert ((model.predict_proba(X) > 0.5) == y).mean() > 0.95
