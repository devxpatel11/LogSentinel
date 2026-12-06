# Neural-network foundations (Week 6: G0–G4)

Code: `app/ml/nn/micrograd.py` (G0), `app/ml/nn/numpy_mlp.py` (G1), `app/ml/nn/torch_mlp.py` (G2),
`ml/training/train_mlp.py` (G3), `ml/training/nn_foundations.py` (the numbers and figures below;
all numbers are in `reports/nn/foundations.json`). Tests: `tests/test_micrograd.py`,
`tests/test_numpy_mlp.py`, `tests/test_torch_mlp.py`.

**L0 declaration.** G0, G1 and G4 are L0 (self-write) tasks. On 2026-12-06 the owner delegated
them to Claude, so this code was written by Claude, not by the owner. The owner's G-CHECK
Explain-Backs ("why += in backward", the backward-pass derivation) still have to be done unaided.

## G0 — micrograd

A `Value` stores a number, its gradient and the operation that produced it. `backward()` sorts the
graph topologically and walks it in reverse, and each node adds `local derivative × upstream
gradient` to its children's `.grad`. It uses `+=` because a value used twice (for example `a` in
`a*b + a`) receives gradient from both paths. Assigning instead of adding would keep only the
last path.

| Check | Result |
|---|---|
| Hand example f = (a·b + c)·d at a=2, b=−3, c=10, d=−2 | f = −8; df/da = d·b = 6, df/db = d·a = −4, df/dc = d = −2, df/dd = a·b + c = 4 (engine agrees) |
| Finite differences vs engine, 3 expressions | max abs error 3.3e-9, 1.3e-10, 7.5e-10 (4 decimal places required) |
| Toy MLP(3, [4, 4, 1]), 4 points, 60 steps | loss 3.546 → 0.0008 |

## G1 — NumPy MLP with manual backpropagation

Shapes: X (N, D) · W1 (D, H) → ReLU → · W2 (H, 1) → sigmoid; binary cross-entropy. The gradient of
BCE(sigmoid(z)) with respect to z simplifies to p − y, so the backward pass is four matrix
products (derivation in the module docstring).

| Check | Result | Target |
|---|---|---|
| Gradient check (centred differences, tiny 2-5-1 net) | max relative error 1.4e-7 | < 1e-5 (investigate > 1e-4) |
| Initial loss, balanced labels | 0.6905 | log 2 = 0.6931 |
| Overfit 10 samples | loss 0.00037 after 3,000 steps | near zero |
| Two moons (400 points, noise 0.2), 2-16-1, lr 0.5, 4,000 steps | loss 0.690 → 0.086, train accuracy 96.5% | loss falls |

![decision boundary](figures/moons_decision_boundary.png)

The boundary is piecewise linear: each ReLU unit contributes one fold. With 16 units the network
bends the line around the inner tips of both moons.

## G2 — PyTorch port

The NumPy initial weights are copied into an `nn.Module` (transposed, because `nn.Linear` stores
(out, in)). In float64 the first forward pass matches exactly (max difference 0.0), and the
gradients differ by at most 5.6e-17 (targets: 1e-6 and 1e-5). `get_device()` picks CPU by
default and CUDA when available (env `DEVICE`); this laptop has no CUDA GPU.

![SGD vs Adam](figures/sgd_vs_adam.png)

**What the plot shows (two sentences).** Both optimisers go through the same three phases (a fast
drop, a plateau near 0.27, then a second drop), so the shape comes
from the problem, not the optimiser. SGD at lr 0.5 drops faster at the start (loss < 0.3 after
33 steps vs 46), but Adam at lr 0.01 leaves the plateau more cleanly and ends lower (0.085 vs
0.096 after 1,000 steps), because its per-parameter step sizes keep moving weights whose gradients
have become small.

## G3 — MLP on log count vectors

Full comparison in `docs/BASELINES.md` (same splits, threshold rule and tuning budget as the
classical baselines; class-weighted `BCEWithLogitsLoss` with `pos_weight` = 29.9; early stopping on
validation PR-AUC). Result on HDFS test: F1 0.9953 mean over seeds 0, 1, 2 (range 0.9952 to 0.9955),
PR-AUC 0.9997. It beats the random forest on F1 (0.977 [0.972, 0.982]; intervals do not overlap)
and ties logistic regression (0.995 [0.993, 0.997]), missing the same 14 anomalies. On counts the
classes are nearly linearly separable, so the hidden layer adds nothing; order information
(Week 7) is where a neural model can add value.

## G4 (optional) — activations, initialisation, optimisers

Network: 4 hidden layers of 64 units on two moons, 500 full-batch steps, seed 0. Statistics are
taken at initialisation. Weight std is 0.01 ("tiny"), He for ReLU and Xavier for tanh ("good"),
or 3.0 ("large").

| Activation | Init | Activation std, layers 1→4 | Weight-gradient norm, layers 1→4 | Final loss SGD (lr 0.1) | Final loss Adam (lr 0.003) |
|---|---|---|---|---|---|
| ReLU | tiny | 0.007, 4e-4, 2e-5, 1e-6 | ≈ 0 everywhere | 0.693 (stuck) | 0.085 |
| ReLU | good | 0.66, 0.71, 0.63, 0.59 | 0.10, 0.62, 0.74, 0.62 | 0.095 | **0.009** |
| ReLU | large | 2.0, 36, 548, 8,580 | 691 to 1,137 | NaN (diverged) | 11.06 |
| tanh | tiny | 0.011, 0.001, 7e-5, 6e-6 | 1e-4 | 0.693 (stuck) | 0.297 |
| tanh | good | 0.52, 0.44, 0.36, 0.31 | 0.12, 0.59, 0.71, 0.59 | 0.104 | 0.066 |
| tanh | large | 0.84, 0.98, 0.98, 0.98 (saturated) | 0.67, 0.50, 0.18, 0.08 | 0.060 | 0.013 |

![activation scale](figures/g4_init_activation.png)

**One page: what trains, what fails, and why.** The scale of the weights decides whether a signal
survives the trip through the layers. Each layer multiplies the activation's spread by roughly
`std × sqrt(fan_in)` (halved for ReLU, which zeroes half the inputs). With std 0.01 and 64 inputs
that factor is about 0.06, so after four layers the activations are a millionth of the input. The
backward pass multiplies by the same weights, so the gradients vanish too. SGD then makes no
progress: the loss stays at log 2 = 0.693, the loss of a constant 50/50 guess. Adam rescues the
tiny-ReLU case because it divides each update by the running size of that parameter's gradient,
so even a minute gradient yields a step of normal size. That works until the signal is so small
that numerical noise dominates, which is why tiny-tanh under Adam only reaches 0.30.

With std 3.0 the factor is about 17 per layer for ReLU, so activations grow 4,000-fold by layer
4. The logits are then huge, the first SGD step overshoots and the loss becomes NaN (exploding
activations and gradients). Adam's normalised steps keep it finite but it is still stuck at a
loss of 11. For tanh, large weights push most units into the flat part of the curve
(90% of units in layers 2 to 4 have |a| > 0.99): activation std sits at the maximum of about 1 and the gradient shrinks layer by layer
(0.67 down to 0.08), the classic saturated, vanishing-gradient picture. On this easy problem it
still trains because the first layers keep some signal.

He initialisation (std = sqrt(2 / fan_in)) for ReLU and Xavier (sqrt(1 / fan_in)) for tanh keep
the activation std near 0.3 to 0.7 in every layer and the gradient norms of the same order in
every layer. Those are the only settings where both optimisers train well, and ReLU + He + Adam is
the fastest (loss 0.009). Dead ReLUs (units that output 0 for all 400 inputs) exist at
initialisation: 0% in layer 1 but 11%, 17% and 16% in layers 2 to 4. That share is identical for
all three scales. With zero biases a ReLU network is scale-equivariant: multiplying the weights by
a constant rescales every activation but does not change which units are active. So scale alone
decides the vanishing or exploding magnitude, and the dead units are a property of the random
directions. For tanh, the share of saturated units (|a| > 0.99) is 0% with tiny and 0 to 0.6% with
Xavier init, but 35%, 90%, 92% and 90% in layers 1 to 4 with std 3.0.

Prediction asked by the masterbook (doubling the learning rate): for SGD + good init, a doubled
lr (0.2) should still converge, faster at first and possibly noisier. For ReLU + large it changes
nothing, because the run already diverges. Adam is less sensitive because its step size is
bounded by lr itself.
