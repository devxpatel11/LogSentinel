"""Token counting for budgets (J0 decision, used by the K1 bundle builder).

The budget is counted with the Qwen3 tokenizer (Apache-2.0, ``Qwen/Qwen3-8B`` on Hugging Face,
not gated). J0 measured (reports/llm/tokenisation.json, 15 log lines): Qwen3 and Gemma 3 split
numbers into single digits and need 1.5-1.9 characters per token on log lines, against 2.2-3.4
for Llama 3.2 and Phi-4-mini. Gemma 3 (the JUDGE) is the least efficient: on the same log lines it
needs 7% more tokens than Qwen3 overall and at most 10% more on one line. The budget is therefore
a Qwen3 count, and every role's ``num_ctx`` (4,096-8,192) leaves more than that 10% of headroom
over a 1,500-token bundle plus its prompt (docs/LLM_NOTES.md).

``token_counter()`` returns a function str -> int. If the tokenizer is not available (no
``tokenizers`` package, or no network and nothing cached), it falls back to a deliberately
pessimistic estimate, ``ceil(len(text) / 1.2)``: the fewest characters per token J0 measured on
any log line with any of the four tokenisers was 1.21, so the estimate over-counts and the budget
still holds.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from functools import lru_cache

log = logging.getLogger(__name__)
TOKENIZER_REPO = "Qwen/Qwen3-8B"


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 1.2)


@lru_cache
def token_counter() -> Callable[[str], int]:
    try:
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(hf_hub_download(TOKENIZER_REPO, "tokenizer.json"))
    except Exception as exc:  # offline / package missing: pessimistic estimate keeps the budget
        log.warning("tokenizer unavailable, using len/1.2 estimate",
                    extra={"fields": {"error": type(exc).__name__}})  # fmt: skip
        return estimate_tokens

    def count(text: str) -> int:
        return len(tok.encode(text, add_special_tokens=False).ids)

    return count
