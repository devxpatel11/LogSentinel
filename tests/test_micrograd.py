"""G0: micrograd gradients equal hand-derived values and finite differences (4 decimals)."""

from __future__ import annotations

import math

import pytest

from app.ml.nn.micrograd import MLP, Value, numerical_grad, train_toy


def test_hand_example_from_mentor_prompt() -> None:
    # f = (a*b + c) * d, a=2, b=-3, c=10, d=-2.  e = a*b = -6; g = e + c = 4; f = g*d = -8
    # df/dd = g = 4; df/dg = d = -2; df/dc = df/dg * 1 = -2; df/de = -2;
    # df/da = df/de * b = -2 * -3 = 6; df/db = df/de * a = -2 * 2 = -4
    a, b, c, d = Value(2.0), Value(-3.0), Value(10.0), Value(-2.0)
    f = (a * b + c) * d
    f.backward()
    assert f.data == -8.0
    assert (a.grad, b.grad, c.grad, d.grad) == (6.0, -4.0, -2.0, 4.0)


EXPRESSIONS = {
    "tanh_neuron": lambda x: (x[0] * x[1] + x[2]).tanh() * x[3],
    "reuse_and_pow": lambda x: (x[0] + x[0] * x[1]) ** 2 / (x[2] + 3.0) - x[3],
    "exp_log_relu": lambda x: (
        ((x[0] * 0.5).exp() + (x[1] * x[1] + 1.0).log()) * (x[2] - x[3]).relu()
    ),
}


@pytest.mark.parametrize("name", EXPRESSIONS)
def test_gradients_match_finite_differences(name: str) -> None:
    f = EXPRESSIONS[name]
    xs = [0.7, -1.3, 2.1, -0.4]
    vals = [Value(x) for x in xs]
    out = f(vals)
    out.backward()
    numeric = numerical_grad(lambda v: f([Value(x) for x in v]).data, xs)
    for v, g in zip(vals, numeric, strict=True):
        assert round(v.grad, 4) == round(g, 4), (name, v.grad, g)


def test_reused_node_accumulates() -> None:
    a = Value(3.0)
    b = a + a  # db/da = 2: both uses must add up (this is why backward uses +=)
    b.backward()
    assert a.grad == 2.0


def test_deep_graph_no_recursion_error() -> None:
    x = Value(1.0)
    y = x
    for _ in range(5000):
        y = y * 1.0001
    y.backward()
    assert math.isclose(x.grad, 1.0001**5000, rel_tol=1e-9)


def test_mlp_loss_decreases() -> None:
    losses = train_toy(steps=60)
    assert losses[-1] < 0.05 < losses[0]
    assert len(MLP(3, [4, 4, 1]).parameters()) == 4 * 4 + 4 * 5 + 1 * 5
