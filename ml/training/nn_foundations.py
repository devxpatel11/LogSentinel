"""Week 6 evidence: micrograd, NumPy MLP, PyTorch port, SGD vs Adam, and the G4 experiment.

    python ml/training/nn_foundations.py

G0  micrograd: toy-MLP loss per step; gradients vs centred finite differences on three expressions.
G1  NumPy MLP: gradient check (max relative error), initial loss on balanced labels (~log 2),
    10-sample overfit, two-moons training and the decision-boundary plot.
G2  PyTorch: the NumPy initial weights copied in; first forward pass and gradients compared;
    SGD vs Adam loss curves on two moons.
G4  (optional) a 4-hidden-layer network on two moons for {ReLU, tanh} x {weight std 0.01, He/Xavier,
    3.0} x {SGD, Adam}: per-layer activation std, gradient norm, share of dead ReLUs, final loss.
Writes reports/nn/foundations.json and docs/figures/{moons_decision_boundary,sgd_vs_adam,
g4_init_activation}.png.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml" / "training"))

import numpy as np  # noqa: E402
import plotstyle  # noqa: E402
import torch  # noqa: E402
from sklearn.datasets import make_moons  # noqa: E402
from torch import nn  # noqa: E402

from app.ml.nn.micrograd import Value, numerical_grad, train_toy  # noqa: E402
from app.ml.nn.numpy_mlp import NumpyMLP, gradient_check  # noqa: E402
from app.ml.nn.torch_mlp import TorchMLP, set_seed, train_full_batch  # noqa: E402

FIGS = ROOT / "docs" / "figures"
OUT = ROOT / "reports" / "nn"


def g0() -> dict:
    losses = train_toy(steps=60, lr=0.1, seed=0)
    exprs = {
        "(a*b + c) * d": lambda v: (v[0] * v[1] + v[2]) * v[3],
        "tanh(a*b) + a**2 / c": lambda v: (v[0] * v[1]).tanh() + v[0] ** 2 / v[2],
        "exp(a) * log(b) - relu(c - d)": lambda v: v[0].exp() * v[1].log() - (v[2] - v[3]).relu(),
    }
    point = [2.0, 3.0, 10.0, -2.0]  # b > 0 so log(b) is defined
    checks = {}
    for name, f in exprs.items():
        vals = [Value(x) for x in point]
        out = f(vals)
        out.backward()
        analytic = [v.grad for v in vals]
        numeric = numerical_grad(lambda xs, f=f: f([Value(x) for x in xs]).data, point)
        checks[name] = max(abs(a - n) for a, n in zip(analytic, numeric, strict=True))
    # the masterbook hand computation: f = (a*b + c) * d at a=2, b=-3, c=10, d=-2
    a, b, c, d = Value(2.0), Value(-3.0), Value(10.0), Value(-2.0)
    f = (a * b + c) * d
    f.backward()
    return {
        "toy_loss_first": losses[0],
        "toy_loss_last": losses[-1],
        "finite_difference_max_abs_error": checks,
        "hand_example": {
            "f": f.data,
            "df/da": a.grad,
            "df/db": b.grad,
            "df/dc": c.grad,
            "df/dd": d.grad,
        },
    }


def moons(n: int = 400, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    x, y = make_moons(n_samples=n, noise=0.2, random_state=seed)
    return x.astype(np.float64), y.astype(np.float64)


def g1() -> tuple[dict, NumpyMLP, np.ndarray, np.ndarray]:
    x, y = moons()
    tiny = NumpyMLP.init(2, 5, seed=1, out_scale=0.5)
    grad = gradient_check(tiny, x[:8], y[:8])
    fresh = NumpyMLP.init(2, 16, seed=0)
    initial = fresh.loss(x, y)
    ten = NumpyMLP.init(2, 32, seed=0, out_scale=0.5)
    ten_losses = ten.fit(x[:10], y[:10], steps=3000, lr=0.5)
    model = NumpyMLP.init(2, 16, seed=0)
    losses = model.fit(x, y, steps=4000, lr=0.5)
    acc = float(((model.predict_proba(x).ravel() >= 0.5) == y).mean())
    res = {"gradient_check_max_rel_error": grad["max"], "gradient_check": grad,
           "initial_loss_balanced": initial, "log2": math.log(2),
           "overfit_10_final_loss": ten_losses[-1], "moons_loss_first": losses[0],
           "moons_loss_last": losses[-1], "moons_train_accuracy": acc}  # fmt: skip
    return res, model, x, y


def plot_boundary(model: NumpyMLP, x: np.ndarray, y: np.ndarray) -> None:
    import matplotlib.pyplot as plt

    plotstyle.setup()
    gx, gy = np.meshgrid(np.linspace(x[:, 0].min() - 0.5, x[:, 0].max() + 0.5, 300),
                         np.linspace(x[:, 1].min() - 0.5, x[:, 1].max() + 0.5, 300))  # fmt: skip
    p = model.predict_proba(np.c_[gx.ravel(), gy.ravel()]).reshape(gx.shape)
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.contourf(gx, gy, p, levels=[0, 0.5, 1], colors=["#dbe9fa", "#fde3d6"], alpha=0.9)
    ax.contour(gx, gy, p, levels=[0.5], colors=[plotstyle.TEXT], linewidths=1.5)
    for cls, color, name in ((0, plotstyle.BLUE, "class 0"), (1, plotstyle.ORANGE, "class 1")):
        m = y == cls
        ax.scatter(x[m, 0], x[m, 1], s=14, color=color, edgecolors="white", linewidths=0.5,
                   label=name)  # fmt: skip
    ax.set_title("NumPy MLP (2-16-1, ReLU, manual backprop): decision boundary p = 0.5")
    ax.legend(loc="lower left")
    ax.grid(False)
    fig.savefig(FIGS / "moons_decision_boundary.png")
    plt.close(fig)


def g2(x: np.ndarray, y: np.ndarray) -> dict:
    import matplotlib.pyplot as plt

    np_model = NumpyMLP.init(2, 16, seed=0)
    t_model = TorchMLP.from_numpy(np_model)
    xt, yt = torch.from_numpy(x), torch.from_numpy(y)
    np_loss = np_model.loss(x, y)
    np_grads = np_model.backward(y)
    logits = t_model(xt)
    loss = nn.functional.binary_cross_entropy_with_logits(logits.squeeze(1), yt)
    loss.backward()
    t_grads = t_model.numpy_grads()
    fwd = float(np.abs(logits.detach().numpy().ravel() - np_model.cache["z2"].ravel()).max())
    grad_diff = max(float(np.abs(np_grads[k] - t_grads[k]).max()) for k in np_grads)

    curves = {}
    for opt, lr in (("sgd", 0.5), ("adam", 0.01)):
        model = TorchMLP.from_numpy(NumpyMLP.init(2, 16, seed=0))
        curves[f"{opt} lr={lr}"] = train_full_batch(model, xt, yt, opt, lr, steps=1000)
    plotstyle.setup()
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    for (name, ls), color in zip(curves.items(), (plotstyle.BLUE, plotstyle.ORANGE), strict=True):
        ax.plot(ls, color=color, label=f"{name} (final loss {ls[-1]:.3f})")
    ax.set_xlabel("full-batch step")
    ax.set_ylabel("training loss (BCE)")
    ax.set_title("Two moons, same initial weights: SGD vs Adam")
    ax.legend(loc="upper right")
    fig.savefig(FIGS / "sgd_vs_adam.png")
    plt.close(fig)
    steps_to = {k: next((i for i, v in enumerate(ls) if v < 0.3), None) for k, ls in curves.items()}
    return {"forward_max_abs_diff": fwd, "grad_max_abs_diff": grad_diff,
            "loss_numpy": np_loss, "loss_torch": float(loss),
            "final_loss": {k: ls[-1] for k, ls in curves.items()},
            "steps_to_loss_below_0.3": steps_to}  # fmt: skip


class Deep(nn.Module):
    def __init__(self, act: str, scale: str, width: int = 64, depth: int = 4) -> None:
        super().__init__()
        dims = [2] + [width] * depth
        self.layers = nn.ModuleList(nn.Linear(a, b) for a, b in zip(dims, dims[1:], strict=False))
        self.out = nn.Linear(width, 1)
        self.act = torch.relu if act == "relu" else torch.tanh
        for lin in self.layers:
            fan_in = lin.weight.shape[1]
            std = {"tiny": 0.01,
                   "good": math.sqrt((2.0 if act == "relu" else 1.0) / fan_in),
                   "large": 3.0}[scale]  # fmt: skip
            nn.init.normal_(lin.weight, 0.0, std)
            nn.init.zeros_(lin.bias)
        self.acts: list[torch.Tensor] = []

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        self.acts = []
        for lin in self.layers:
            x = self.act(lin(x))
            x.retain_grad()
            self.acts.append(x)
        return self.out(x)


def g4(x: np.ndarray, y: np.ndarray) -> list[dict]:
    xt, yt = torch.from_numpy(x).float(), torch.from_numpy(y).float()
    rows = []
    for act in ("relu", "tanh"):
        for scale in ("tiny", "good", "large"):
            for opt_name, lr in (("sgd", 0.1), ("adam", 0.003)):
                set_seed(0)
                model = Deep(act, scale)
                opt = (torch.optim.SGD if opt_name == "sgd" else torch.optim.Adam)(
                    model.parameters(), lr=lr
                )
                first = None
                for step in range(500):
                    opt.zero_grad()
                    loss = nn.functional.binary_cross_entropy_with_logits(model(xt).squeeze(1), yt)
                    loss.backward()
                    if step == 0:  # statistics at initialisation
                        first = {
                            "act_std": [float(a.std()) for a in model.acts],
                            "grad_norm": [float(lin.weight.grad.norm()) for lin in model.layers],
                            "dead_relu": [float((a <= 0).all(dim=0).float().mean())
                                          for a in model.acts] if act == "relu" else None,
                            "saturated_tanh": [float((a.abs() > 0.99).float().mean())
                                               for a in model.acts] if act == "tanh" else None,
                        }  # fmt: skip
                    opt.step()
                rows.append({"activation": act, "init": scale, "optimizer": opt_name, "lr": lr,
                             "final_loss": float(loss), **first})  # fmt: skip
    return rows


LABELS = {"tiny": "weight std 0.01", "good": "He (ReLU) / Xavier (tanh)", "large": "weight std 3.0"}


def plot_g4(rows: list[dict]) -> None:
    import matplotlib.pyplot as plt

    plotstyle.setup()
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    colors = {"tiny": plotstyle.BLUE, "good": plotstyle.ORANGE, "large": plotstyle.AQUA}
    for ax, act in zip(axes, ("relu", "tanh"), strict=True):
        for scale in ("tiny", "good", "large"):
            r = next(r for r in rows if r["activation"] == act and r["init"] == scale)
            ax.plot(range(1, 5), r["act_std"], "-o", color=colors[scale], label=LABELS[scale])
        ax.set_yscale("log")
        ax.set_xticks(range(1, 5))
        ax.set_xlabel("hidden layer")
        ax.set_ylabel("activation std at initialisation")
        ax.set_title(f"{act}: activation scale through depth")
        ax.legend(loc="best")
    fig.savefig(FIGS / "g4_init_activation.png")
    plt.close(fig)


def main() -> int:
    FIGS.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_default_dtype(torch.float32)
    res = {"G0": g0()}
    res["G1"], model, x, y = g1()
    plot_boundary(model, x, y)
    res["G2"] = g2(x, y)
    res["G4"] = g4(x, y)
    plot_g4(res["G4"])
    (OUT / "foundations.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "G4"}, indent=2))
    for r in res["G4"]:
        print(f"{r['activation']:5s} {r['init']:6s} {r['optimizer']:5s} final loss "
              f"{r['final_loss']:.4f}  act std {[round(s, 3) for s in r['act_std']]}  "
              f"grad norm {[round(g, 4) for g in r['grad_norm']]}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
