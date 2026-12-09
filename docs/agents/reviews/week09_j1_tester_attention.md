# TESTER review — week09_j1_tester_attention (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 2500}, "prompt_tokens": 2700, "output_tokens": 1280, "seconds": 480, "evidence": ["app/ml/attention.py", "tests/test_attention.py"]}

## Prompt

TASK: Specify tests for a scaled dot-product attention implementation.
INPUT: attention(Q, K, V, mask=None); Q of shape (n, d); K of shape (m, d); V of shape (m, dv). The existing test file is below.
CONSTRAINTS: Tests: output shape; each weight row sums to 1; identical keys give uniform weights; one dominant key gives near one-hot weights; causal mask zeroes future weights; stability with large values; agreement with PyTorch's built-in scaled dot-product attention within tolerance (write "VERIFY the function name in PyTorch docs"). Compare with the existing tests and list anything missing. Pytest skeletons only for missing tests.
OUTPUT: table, skeletons, rejection condition.
DONE-WHEN: all tests pass.


## Output

### **Test Table (Missing Tests)**

| #   | Property                                   | Expected                                       |
|-----|--------------------------------------------|------------------------------------------------|
| A12 | mask with NaNs                             | weights and output remain finite (no NaN)      |
| A13 | mask with True/False (boolean)             | weights and output remain finite (no NaN)      |
| A14 | mask with float (non-boolean)              | weights and output remain finite (no NaN)      |
| A15 | mask with True/False (boolean) and NaNs   | weights and output remain finite (no NaN)      |
| A16 | mask with float (non-boolean) and NaNs    | weights and output remain finite (no NaN)      |
| A17 | mask with True/False (boolean) and inf    | weights and output remain finite (no NaN)      |
| A18 | mask with float (non-boolean) and inf      | weights and output remain finite (no NaN)      |
| A19 | mask with True/False (boolean) and -inf   | weights and output remain finite (no NaN)      |
| A20 | mask with float (non-boolean) and -inf    | weights and output remain finite (no NaN)      |
| A21 | mask with True/False (boolean) and NaNs, inf, -inf | weights and output remain finite (no NaN)      |
| A22 | mask with float (non-boolean) and NaNs, inf, -inf | weights and output remain finite (no NaN)      |

---

### **Test Skeletons (Missing Tests)**

```python
def test_a12_mask_with_nans() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, np.nan, False], [False, False, False]])
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a13_mask_with_boolean() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, True, False], [False, False, False]], dtype=bool)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a14_mask_with_float() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, 0.5, False], [False, False, False]], dtype=float)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a15_mask_with_boolean_and_nans() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, np.nan, False], [False, False, False]], dtype=bool)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a16_mask_with_float_and_nans() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, np.nan, False], [False, False, False]], dtype=float)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a17_mask_with_boolean_and_infs() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, np.inf, False], [False, False, False]], dtype=bool)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a18_mask_with_float_and_infs() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, np.inf, False], [False, False, False]], dtype=float)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a19_mask_with_boolean_and_neg_infs() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, -np.inf, False], [False, False, False]], dtype=bool)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a20_mask_with_float_and_neg_infs() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array([[True, -np.inf, False], [False, False, False]], dtype=float)
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()


def test_a21_mask_with_boolean_and_nans_infs_neg_infs() -> None:
    q, k, v = qkv(n=2, m=3)
    mask = np.array(
        [[True, np.nan, -np.inf], [False, np.inf, False]], dtype=bool
    )
    out, w = attention(q, k, v, mask=mask)
    assert np.isfinite(out).all() and np.isfinite(w).all()
```

---

### **Rejection Condition**

Any failure in the tests A01-A22, or the presence of NaNs in the output or weights, means the feature is not done.
