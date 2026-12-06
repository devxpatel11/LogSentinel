"""Two-layer MLP with manual backpropagation in NumPy (G1).

Shapes (N samples, D inputs, H hidden units):

    X  (N, D)   W1 (D, H)   b1 (H,)    z1 = X @ W1 + b1   (N, H)    h = relu(z1)     (N, H)
                W2 (H, 1)   b2 (1,)    z2 = h @ W2 + b2   (N, 1)    p = sigmoid(z2)  (N, 1)

Loss: binary cross-entropy, mean over the batch, L = -mean(y log p + (1 - y) log(1 - p)).

Backward (derived on paper; d/dz2 of BCE(sigmoid(z2)) simplifies to p - y):

    dz2 = (p - y) / N            (N, 1)
    dW2 = h.T @ dz2              (H, 1)     db2 = dz2.sum(0)   (1,)
    dh  = dz2 @ W2.T             (N, H)
    dz1 = dh * (z1 > 0)          (N, H)     ReLU passes gradient only where it was active
    dW1 = X.T @ dz1              (D, H)     db1 = dz1.sum(0)   (H,)

The loss is computed from the logits in a numerically stable form,
``mean(softplus(z2) - y * z2)``, which equals BCE but never takes log(0).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

PARAMS = ("W1", "b1", "W2", "b2")


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.tanh(0.5 * z))  # stable for large |z|


def softplus(z: np.ndarray) -> np.ndarray:
    return np.logaddexp(0.0, z)


@dataclass
class NumpyMLP:
    W1: np.ndarray
    b1: np.ndarray
    W2: np.ndarray
    b2: np.ndarray
    cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def init(cls, d: int, h: int, seed: int = 0, out_scale: float = 0.01) -> NumpyMLP:
        """He initialisation for the ReLU layer; a small output layer so the first p is ~0.5."""
        rng = np.random.default_rng(seed)
        return cls(
            W1=rng.normal(0.0, np.sqrt(2.0 / d), size=(d, h)),
            b1=np.zeros(h),
            W2=rng.normal(0.0, out_scale, size=(h, 1)),
            b2=np.zeros(1),
        )

    def params(self) -> dict[str, np.ndarray]:
        return {k: getattr(self, k) for k in PARAMS}

    def forward(self, X: np.ndarray) -> np.ndarray:
        """Returns the logits z2 (N, 1) and caches what backward needs."""
        z1 = X @ self.W1 + self.b1
        h = np.maximum(z1, 0.0)
        z2 = h @ self.W2 + self.b2
        self.cache = {"X": X, "z1": z1, "h": h, "z2": z2}
        return z2

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return sigmoid(self.forward(X)).ravel()

    @staticmethod
    def loss_from_logits(z2: np.ndarray, y: np.ndarray) -> float:
        y = y.reshape(-1, 1)
        return float(np.mean(softplus(z2) - y * z2))

    def loss(self, X: np.ndarray, y: np.ndarray) -> float:
        return self.loss_from_logits(self.forward(X), y)

    def backward(self, y: np.ndarray) -> dict[str, np.ndarray]:
        c = self.cache
        n = c["X"].shape[0]
        dz2 = (sigmoid(c["z2"]) - y.reshape(-1, 1)) / n
        dW2 = c["h"].T @ dz2
        db2 = dz2.sum(axis=0)
        dh = dz2 @ self.W2.T
        dz1 = dh * (c["z1"] > 0)
        dW1 = c["X"].T @ dz1
        db1 = dz1.sum(axis=0)
        return {"W1": dW1, "b1": db1, "W2": dW2, "b2": db2}

    def step(self, grads: dict[str, np.ndarray], lr: float) -> None:
        for k in PARAMS:
            getattr(self, k)[...] -= lr * grads[k]  # in place: plain gradient descent

    def fit(self, X: np.ndarray, y: np.ndarray, steps: int, lr: float) -> list[float]:
        losses = []
        for _ in range(steps):
            losses.append(self.loss(X, y))
            self.step(self.backward(y), lr)
        return losses


def gradient_check(model: NumpyMLP, X: np.ndarray, y: np.ndarray, eps: float = 1e-6) -> dict:
    """Centred finite differences on every parameter entry.

    relative error = |analytic - numeric| / max(|analytic| + |numeric|, 1e-12)
    Acceptable: < 1e-5 in float64. A ReLU unit whose pre-activation is within eps of 0 can
    give a rare large error (the function has a kink there), which is not a bug.
    """
    model.loss(X, y)
    analytic = model.backward(y)
    worst: dict[str, float] = {}
    for name in PARAMS:
        p = getattr(model, name)
        numeric = np.zeros_like(p)
        it = np.nditer(p, flags=["multi_index"])
        for _ in it:
            i = it.multi_index
            old = p[i]
            p[i] = old + eps
            up = model.loss(X, y)
            p[i] = old - eps
            down = model.loss(X, y)
            p[i] = old
            numeric[i] = (up - down) / (2 * eps)
        rel = np.abs(analytic[name] - numeric) / np.maximum(
            np.abs(analytic[name]) + np.abs(numeric), 1e-12
        )
        worst[name] = float(rel.max())
    worst["max"] = max(worst.values())
    return worst
