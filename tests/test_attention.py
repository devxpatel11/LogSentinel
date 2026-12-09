"""Tests for NumPy scaled dot-product attention (J1; TESTER prompt "Attention tests").

| #   | Property                                   | Expected                                       |
|-----|--------------------------------------------|------------------------------------------------|
| A01 | output and weight shapes                   | (n, dv) and (n, m)                             |
| A02 | every weight row sums to 1, all >= 0       | allclose(1)                                    |
| A03 | identical keys                             | uniform weights 1/m; output = mean of V        |
| A04 | one key far more similar than the others   | weights near one-hot; output near that value   |
| A05 | causal mask                                | weights above the diagonal exactly 0           |
| A06 | causal mask, row 0                         | output row 0 = V[0] (only itself visible)      |
| A07 | large values (1e4)                         | finite, no NaN/overflow                        |
| A08 | agreement with torch SDPA (no mask, causal, boolean mask) | atol 1e-6                       |
| A09 | scaling                                    | without /sqrt(d) weights are sharper           |
| A10 | shape errors                               | ValueError                                     |
| A11 | fully masked row                           | zero weights, zero output (no NaN)             |
Rejection condition: any failure, or a NaN anywhere in A01-A11.
"""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.attention import attention, causal_mask, softmax

RNG = np.random.default_rng(0)


def qkv(n=4, m=6, d=8, dv=5):  # type: ignore[no-untyped-def]
    return RNG.normal(size=(n, d)), RNG.normal(size=(m, d)), RNG.normal(size=(m, dv))


def test_a01_shapes() -> None:
    q, k, v = qkv()
    out, w = attention(q, k, v)
    assert out.shape == (4, 5) and w.shape == (4, 6)


def test_a02_rows_sum_to_one() -> None:
    out, w = attention(*qkv())
    assert np.allclose(w.sum(axis=1), 1.0) and (w >= 0).all()


def test_a03_identical_keys_give_uniform_weights() -> None:
    q, _, v = qkv()
    k = np.tile(RNG.normal(size=(1, 8)), (6, 1))
    out, w = attention(q, k, v)
    assert np.allclose(w, 1 / 6)
    assert np.allclose(out, v.mean(axis=0))


def test_a04_dominant_key_gives_one_hot() -> None:
    k = np.eye(6, 8)
    q = 50 * k[[2]]  # query aligned with key 2 only
    v = RNG.normal(size=(6, 3))
    out, w = attention(q, k, v)
    assert w[0, 2] > 0.999 and np.allclose(out[0], v[2], atol=1e-2)


def test_a05_causal_mask_zeroes_the_future() -> None:
    q, k, v = qkv(n=5, m=5)
    _, w = attention(q, k, v, mask=causal_mask(5))
    assert np.all(w[np.triu_indices(5, k=1)] == 0.0)
    assert np.allclose(w.sum(axis=1), 1.0)


def test_a06_first_position_sees_only_itself() -> None:
    q, k, v = qkv(n=5, m=5)
    out, _ = attention(q, k, v, mask=causal_mask(5))
    assert np.allclose(out[0], v[0])


def test_a07_stable_with_large_values() -> None:
    q, k, v = qkv()
    out, w = attention(q * 1e4, k * 1e4, v)
    assert np.isfinite(out).all() and np.isfinite(w).all()
    assert np.allclose(w.sum(axis=1), 1.0)


@pytest.mark.parametrize("kind", ["none", "causal", "random"])
def test_a08_matches_torch_sdpa(kind: str) -> None:
    torch = pytest.importorskip("torch")
    # VERIFIED in the PyTorch docs: torch.nn.functional.scaled_dot_product_attention(query, key,
    # value, attn_mask=None, ...); a boolean attn_mask uses True = "takes part in attention".
    sdpa = torch.nn.functional.scaled_dot_product_attention
    q, k, v = qkv(n=5, m=5)
    mask = None
    if kind == "causal":
        mask = causal_mask(5)
    elif kind == "random":
        mask = RNG.random((5, 5)) > 0.4
        mask[:, 0] = True  # every query keeps at least one key
    out, _ = attention(q, k, v, mask=mask)
    t = [torch.tensor(x, dtype=torch.float64) for x in (q, k, v)]
    ref = sdpa(*t, attn_mask=None if mask is None else torch.tensor(mask))
    assert np.allclose(out, ref.numpy(), atol=1e-6)


def test_a09_scaling_softens_the_weights() -> None:
    q, k, v = qkv(d=256)
    _, w = attention(q, k, v)
    unscaled = softmax(q @ k.T)  # what attention would do without dividing by sqrt(d)
    assert unscaled.max(axis=1).mean() > w.max(axis=1).mean()


def test_a10_shape_errors() -> None:
    q, k, v = qkv()
    with pytest.raises(ValueError, match="width"):
        attention(q[:, :3], k, v)
    with pytest.raises(ValueError, match="one row per key"):
        attention(q, k, v[:2])
    with pytest.raises(ValueError, match="mask shape"):
        attention(q, k, v, mask=np.ones((2, 2), bool))


def test_a11_fully_masked_row_is_zero_not_nan() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, True, False], [False, False, False]])
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.allclose(w[1], 0) and np.allclose(out[1], 0)


def test_a12_non_boolean_mask_is_refused() -> None:
    """TESTER J1 review: a float mask would be cast silently (-inf and NaN become True = attend).

    PyTorch's float attn_mask is additive (0 = attend, -inf = block), the opposite reading of a
    cast to bool, so a float or integer mask must raise instead of being guessed.
    """
    q, k, v = qkv(n=2, m=3)
    additive = np.array([[0.0, -np.inf, -np.inf], [0.0, 0.0, -np.inf]])
    with pytest.raises(TypeError, match="boolean"):
        attention(q, k, v, mask=additive)
    with pytest.raises(TypeError, match="boolean"):
        attention(q, k, v, mask=np.ones((2, 3), dtype=int))
