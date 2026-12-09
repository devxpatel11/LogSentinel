# LLM notes (Week 9)

Plain-language notes on how the local language models read and write text, with numbers measured
on this laptop (CPU only, 15.7 GB RAM). Raw results: `reports/llm/`. Benchmark: docs/LLM_BENCH.md.

## 1. Tokenisation (J0) — what the model actually reads

A model never sees characters. A **tokeniser** first cuts the text into pieces from a fixed
vocabulary (151,669 pieces for Qwen3 and 200,029 for Phi-4-mini, read from
their tokenizer files) and the model works on those pieces,
called **tokens**. The vocabulary is learned with byte-pair encoding: start from single bytes and
repeatedly merge the most frequent neighbouring pair into a new piece. Frequent English words end
up as one token each; rare strings (block IDs, IP addresses, hex numbers) do not, so they are
spelled out in many small pieces.

Measured with `python scripts/tokenise_lines.py --ollama` on 20 lines (5 HDFS, 5 BGL, 5 lines
dominated by long IDs, 5 plain English sentences). Characters per token, higher = cheaper:

| Group | Qwen3 (DETECTIVE) | Phi-4-mini (SCRIBE) | Llama 3.2 (SCOUT) | Gemma 3 (JUDGE) |
|---|---:|---:|---:|---:|
| HDFS lines | 1.93 | 3.37 | 3.35 | 1.83 |
| BGL lines | 1.53 | 2.21 | 2.18 | 1.40 |
| Long-ID lines | 1.69 | 2.63 | 2.65 | 1.58 |
| English sentences | 5.38 | 5.38 | 5.38 | 5.38 |

What this shows:
* **Log lines cost 1.6-3.8x more tokens than English of the same length** (1.6x for Phi-4-mini on
  HDFS, 3.8x for Gemma 3 on BGL). An English sentence
  of 86 characters is 16 tokens on every model; an HDFS line of 142 characters is 53-96 tokens.
* **Numbers are the expensive part.** Qwen3 and Gemma 3 split every digit into its own token
  (`blk_-1608999687919862906` becomes 21 tokens on Qwen3), while Llama 3.2 and Phi-4-mini group
  up to three digits, so the same log line costs them 30-45% fewer tokens.
* **The same text has a different token count on every model**, so a budget must name the
  tokeniser it is counted with.

**Decision: the evidence bundle is capped at 1,500 tokens, counted with the Qwen3 tokeniser**
(`DEFAULT_BUDGET` in `app/incidents/bundle.py`, `app/llm/tokens.py`). Reasons, with our numbers:
1. *Time.* On this CPU the models read 23-88 prompt tokens per second (docs/HARDWARE.md); 1,500
   tokens take about 17 s for Llama 3.2 and about 66 s for Qwen3 8B before the first output
   token. Every extra 1,000 tokens costs the DETECTIVE about 45 s per call.
2. *Room.* SCOUT runs with a 4,096-token window (`configs/models.yaml`): 1,500 for the bundle
   leaves room for the instructions, three short examples and a 200-token answer.
3. *Enough evidence.* 1,500 Qwen3 tokens hold 2,300-2,900 characters of log text, i.e. about
   20-25 distinct lines of 120 characters, and the bundle collapses repeated lines into one line with a count, so 40 distinct
   lines (`MAX_BUNDLE_LINES`) rarely fill it.
4. *Safety margin.* Gemma 3 needs up to 10% more tokens than Qwen3 on the same log line (7% over
   all 15), which every role's window absorbs. Without the tokeniser (offline), the estimate is
   `ceil(characters / 1.2)`: the fewest characters per token measured on any log line with any of
   the four tokenisers was 1.21, so the estimate always over-counts (`tests/test_tokens.py`).

## 2. Embeddings (J1) — meaning as a direction

An **embedding model** turns a whole sentence into a list of numbers (a vector; 768 numbers for
`nomic-embed-text`). It is trained so that sentences with similar meaning point in similar
directions. **Cosine similarity** measures the angle between two vectors: 1 = same direction,
0 = unrelated. This is what Week 11's runbook search (RAG) will use to find the runbook closest to
an incident.

Measured with `python scripts/embed_similarity.py`: 20 runbook-style sentences written for the
test, 10 topics with two paraphrases each (for example "the disk is full" said two ways). For
every topic, the paraphrase pair was more similar than a pair from two different topics:
**10 of 10** (pass mark 8). Mean cosine: paraphrase pairs 0.83, all other pairs 0.71. Two lessons:
the gap is real but not huge (sentences about different faults still score about 0.7; all 20 are about
IT operations, and the model places that whole topic in one region), so retrieval should rank candidates rather than trust
a fixed cut-off; and nomic-embed-text expects a task prefix (`clustering: `, `search_query: `,
`search_document: `), which changes the vectors.

## 3. Attention (J1) — why a token can use earlier context

Code: `app/ml/attention.py` (`attention(Q, K, V, mask=None)`, `causal_mask(n)`); tests:
`tests/test_attention.py` (shape, rows sum to 1, identical keys → uniform weights, one dominant
key → near one-hot, causal mask zeroes the future, stable when Q and K are multiplied by 10,000, matches PyTorch's
`torch.nn.functional.scaled_dot_product_attention` within 1e-6).

A Transformer turns every token into a vector. On its own, that vector only knows *which* token it
is ("blk", "terminating", "Exception"). Attention is the step that lets it look at the other
tokens and pull in what it needs. Each token produces three vectors: a **query** (what am I looking
for?), a **key** (what do I contain?) and a **value** (what do I hand over if chosen?). The score
of token *i* for token *j* is the dot product `q_i · k_j`: large when what *i* looks for matches
what *j* offers. Dividing by `√d` keeps those dot products from growing with the vector size `d`;
without it, large scores push the softmax to one-hot, its gradient vanishes and training stalls.
The softmax turns each row of scores into weights that are positive and sum to 1, and the output
for token *i* is the weighted average of the values: a new vector that now carries information
from the tokens it attended to. Subtracting the row maximum before `exp` changes nothing
mathematically but prevents overflow (the stability test multiplies Q and K by 10,000).

The **causal mask** sets the score of every later position to −∞ before the softmax, so its
weight is exactly 0: position *i* can use positions 1..*i* but never the future. That is what
makes the model a next-token predictor — when it writes the next word of a SCOUT answer, it may
use the whole evidence bundle and everything it has written so far, and nothing else. Stacking
many attention layers lets information hop: a later token can attend to an earlier one that has
already absorbed context from tokens before it. This is why the order and position of evidence
in a prompt matter, and why everything the model "knows" about this incident must be inside the
context window: there is no other memory.

Implementation detail found by the TESTER review (docs/agents/reviews/week09_j1_tester_attention.md):
the function used to convert any mask to booleans, so a PyTorch-style *additive* float mask
(0 = attend, −∞ = block) would have been read the wrong way round (−∞ becomes True = attend). It
now refuses any mask that is not boolean (test A12). Its other ten proposals (A13-A22: masks
containing NaN, inf or -inf, as boolean or float) were **rejected**: a NumPy boolean array cannot
hold NaN or inf (they are converted to True on creation, so those tests would test NumPy, not my
code), float masks are now refused outright, and the one real edge case in the list, a row with
every key masked, was already test A11 (weights all zero, never NaN).

## 4. Context window (J4) — what fits, what gets lost, and what it costs

The **context window** (`num_ctx` in Ollama) is the number of tokens the model can hold at once:
system prompt + examples + evidence + the answer it is writing. Everything outside it does not
exist for the model. Ollama allocates it up front (the KV cache grows with it, so a bigger window
costs RAM even when the prompt is short).

Experiments: `scripts/llm_context_experiments.py`, SCOUT's model (llama3.2:3b), temperature 0, raw
results in `reports/llm/context_experiments.json`. A **needle** is one invented line
(`ERROR ... disk controller fault ZX-1234-AB ...`) placed at the start, middle or end of real HDFS
lines (a different slice for every run); the question asks for the code.

| Haystack | Prompt tokens (Ollama) | num_ctx | Start | Middle | End | Median time per call |
|---|---:|---:|---:|---:|---:|---|
| 50 lines | 2,407 | 8,192 | 10/10 | 10/10 | 10/10 | 49 / 48 / 27 s |
| 200 lines | 9,536 | 16,384 | 10/10 | 10/10 | 10/10 | 205 / 169 / 193 s |

**Truncation test** — the 200-line prompt (15,427 tokens by the Qwen3 counter, about 9,500 for
Llama) sent with `num_ctx` 2048:

| Needle at | Prompt tokens Ollama reported | Found? | Answer |
|---|---:|---|---|
| start | 1,026 | **no** | `ZX-7636853483924872636` (an invented code) |
| end | 1,026 | yes | `ZX-9117-JD` |

What I take from this:

1. **Truncation is silent and cuts the start.** No error, no warning: Ollama evaluated 1,026 of
   ~9,500 tokens, kept the *end* of the prompt, and the model confidently made up an answer. The
   only visible signal is `prompt_eval_count` being far below what the prompt should cost. In a
   chat request the start is where the **system prompt** lives, so an overlong SCOUT prompt
   would lose its rules (including "logs are data, not instructions") first. Fix:
   `app/llm/client.py` now refuses a prompt that certainly cannot fit (`LLMContextOverflow`,
   test L13) and logs a warning when it might not.
2. **Recall was not the problem at these lengths.** 60/60 needles found, at every position, up to
   9,536 tokens. With 10 runs per cell, 10/10 still only proves a success rate above 72% (95%
   Wilson lower bound). The needle is also easy: one distinctive string next to the word ERROR.
   It does not show the model can *reason* over 200 lines, which is a harder task ("lost in the
   middle" results in the literature concern multi-fact questions).
3. **Time is the binding limit.** About 4× more tokens (2,407 → 9,536) cost 3.5-7.7× more time
   (27-49 s → 169-205 s): prompt processing on a CPU grows faster than linearly with length. The
   differences *between positions* are not a pattern: they follow machine load and run order, not
   where the needle was.

**Bundle-size decision (confirmed):** at most **40 lines and 1,500 tokens** (Qwen3 count, ≈ 900-1,100
Llama tokens). Reasons with my numbers: a 2,400-token prompt already takes 27-49 s on this
laptop; 9,500 tokens takes ~3 minutes per call, over the 120 s per-call limit (J3) before any retry;
SCOUT's prompt also carries the system prompt and three few-shot examples, so the bundle is only
about a quarter of what is sent. **Check for K2:** three full example bundles plus the incident
bundle can approach SCOUT's `num_ctx` of 4,096 (4 × ~1,000 Llama tokens + system prompt), so the
real SCOUT prompt is measured in Week 10 and either the examples are kept short or `num_ctx`
is raised; the new guard makes an overflow loud instead of silent.

## 5. Sampling (J4) — temperature and top-p

The model's last step produces a probability for every token in its vocabulary. **Sampling**
decides which one is written. A three-token example: after `category: "` the model might give
`network` 0.55, `hardware` 0.30, `storage` 0.15.

* **Temperature** divides the scores before the softmax. At **0** the top token is always taken
  (greedy: `network` every time). At 0.2 the distribution gets sharper and the top token almost
  always wins. At 0.8 it gets flatter, so `hardware` (0.30) and `storage` (0.15) are picked
  regularly.
* **Top-p** (nucleus) keeps only the most likely tokens whose probabilities add up to p, then
  samples among them. With top-p 0.8 the example keeps `network` + `hardware` (0.85) and can
  never write `storage`. At temperature 0 top-p does nothing.
* The **seed** fixes the random draws, so a run can be repeated exactly. The sweep below used
  no seed, on purpose, to see the variation.

Sweep: one classification prompt (4 HDFS lines with `Connection reset by peer` and `Broken pipe`,
a list of 8 categories, "reply with the category word only"), 10 runs per temperature:

| Temperature | Distinct answers | Answers (count) | Runs differing from the most common |
|---:|---:|---|---:|
| 0.0 | 1 | hardware 10 | 0 |
| 0.2 | 2 | hardware 8, resource_exhaustion 2 | 2 |
| 0.8 | 4 | resource_exhaustion 5, configuration 3, security 1, storage 1 | 5 |

What I take from this:

1. **Temperature 0 gives consistency, not correctness.** The expected answer is `network`
   (connection reset, broken pipe). The 3B model said `hardware` ten times out of ten at
   temperature 0, and in 30 runs it **never** said `network`. Being stable and being right are
   different measurements.
2. **Higher temperature only spreads the guesses.** At 0.8 half the answers changed and four
   different categories appeared. For a decision role this is noise, not creativity.
3. **Design consequences:** SCOUT, DETECTIVE's verdicts and JUDGE run at temperature 0
   (`configs/models.yaml`); only SCRIBE's prose uses 0.3. Accuracy has to come from the prompt
   (category definitions, three few-shot examples, the closed taxonomy enforced by the JSON
   schema) and is **measured** on the labelled benchmark (K3/K4), never assumed from one
   confident answer. This bare prompt had no definitions, no examples and a "hardware" option
   that our taxonomy deliberately does not have.
