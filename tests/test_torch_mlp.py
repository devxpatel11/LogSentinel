"""G2: the PyTorch MLP reproduces the NumPy MLP (forward ~1e-6, gradients ~1e-5) and trains."""

from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from sklearn.datasets import make_moons  # noqa: E402

from app.ml.nn.numpy_mlp import NumpyMLP  # noqa: E402
from app.ml.nn.torch_mlp import TorchMLP, get_device, train_full_batch  # noqa: E402


def data(n: int = 64, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    X, y = make_moons(n_samples=n, noise=0.2, random_state=seed)
    return X, y.astype(float)


def test_forward_matches_numpy() -> None:
    X, _ = data()
    np_model = NumpyMLP.init(2, 16, seed=3, out_scale=0.5)
    t_model = TorchMLP.from_numpy(np_model)
    z_np = np_model.forward(X)
    z_t = t_model(torch.from_numpy(X)).detach().numpy()
    assert np.abs(z_np - z_t).max() < 1e-6


def test_gradients_match_numpy() -> None:
    X, y = data()
    np_model = NumpyMLP.init(2, 16, seed=3, out_scale=0.5)
    np_model.loss(X, y)
    g_np = np_model.backward(y)

    t_model = TorchMLP.from_numpy(np_model)
    loss = torch.nn.BCEWithLogitsLoss()(
        t_model(torch.from_numpy(X)).squeeze(1), torch.from_numpy(y)
    )
    loss.backward()
    assert abs(loss.item() - np_model.loss(X, y)) < 1e-9
    for name, g in t_model.numpy_grads().items():
        assert np.abs(g - g_np[name]).max() < 1e-5, name


def test_sgd_and_adam_both_learn() -> None:
    X, y = data(n=200)
    Xt, yt = torch.from_numpy(X).float(), torch.from_numpy(y).float()
    for opt, lr in (("sgd", 0.5), ("adam", 0.01)):
        torch.manual_seed(0)
        losses = train_full_batch(TorchMLP(2, 16), Xt, yt, opt, lr, steps=200)
        assert losses[-1] < 0.6 * losses[0], opt


def test_device_defaults_to_cpu_without_cuda(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEVICE", "cpu")
    assert get_device().type == "cpu"
    monkeypatch.setenv("DEVICE", "auto")
    assert get_device().type == ("cuda" if torch.cuda.is_available() else "cpu")
