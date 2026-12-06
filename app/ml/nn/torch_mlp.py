"""The G1 network rebuilt in PyTorch (G2), and the session-count MLP used in G3.

``TorchMLP`` has exactly the NumPy layout (Linear D->H, ReLU, Linear H->1) so NumPy weights can be
copied in and the first forward pass and gradients compared. Note the transpose: NumPy stores
W1 as (D, H) and computes X @ W1; ``nn.Linear`` stores weight as (H, D) and computes X @ W.T.

Autograd replaces the hand-written backward pass: ``loss.backward()`` fills ``p.grad`` for every
parameter, ``optimizer.step()`` applies the update and ``optimizer.zero_grad()`` resets the
accumulated gradients (the same ``+=`` reason as in micrograd).
"""

from __future__ import annotations

import os

import numpy as np
import torch
from torch import nn


def get_device(preference: str | None = None) -> torch.device:
    """DEVICE=cpu|cuda|auto (default auto): CUDA when available, otherwise CPU."""
    pref = (preference or os.environ.get("DEVICE", "auto")).lower()
    if pref == "cuda" or (pref == "auto" and torch.cuda.is_available()):
        return torch.device("cuda")
    return torch.device("cpu")


def set_seed(seed: int) -> None:
    import random

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


class TorchMLP(nn.Module):
    def __init__(self, d: int, h: int, dropout: float = 0.0) -> None:
        super().__init__()
        self.fc1 = nn.Linear(d, h)
        self.drop = nn.Dropout(dropout)
        self.fc2 = nn.Linear(h, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # returns logits (N, 1)
        return self.fc2(self.drop(torch.relu(self.fc1(x))))

    @classmethod
    def from_numpy(cls, np_model) -> TorchMLP:  # type: ignore[no-untyped-def]
        d, h = np_model.W1.shape
        model = cls(d, h).double()
        with torch.no_grad():
            model.fc1.weight.copy_(torch.from_numpy(np_model.W1.T.copy()))
            model.fc1.bias.copy_(torch.from_numpy(np_model.b1.copy()))
            model.fc2.weight.copy_(torch.from_numpy(np_model.W2.T.copy()))
            model.fc2.bias.copy_(torch.from_numpy(np_model.b2.copy()))
        return model

    def numpy_grads(self) -> dict[str, np.ndarray]:
        """Gradients in the NumPy layout, for comparison with NumpyMLP.backward()."""
        return {
            "W1": self.fc1.weight.grad.detach().numpy().T,
            "b1": self.fc1.bias.grad.detach().numpy(),
            "W2": self.fc2.weight.grad.detach().numpy().T,
            "b2": self.fc2.bias.grad.detach().numpy(),
        }


def train_full_batch(
    model: nn.Module, X: torch.Tensor, y: torch.Tensor, optimizer: str, lr: float, steps: int
) -> list[float]:
    """Full-batch training loop; returns the loss per step (for the SGD vs Adam plot)."""
    opt = (torch.optim.SGD if optimizer == "sgd" else torch.optim.Adam)(model.parameters(), lr=lr)
    loss_fn = nn.BCEWithLogitsLoss()
    losses = []
    for _ in range(steps):
        opt.zero_grad()
        loss = loss_fn(model(X).squeeze(1), y)
        loss.backward()
        opt.step()
        losses.append(loss.item())
    return losses
