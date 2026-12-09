"""The offline token estimate must never under-count (J0 measurement as the reference)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm.tokens import estimate_tokens

MEASURED = Path(__file__).resolve().parents[1] / "reports" / "llm" / "tokenisation.json"


@pytest.mark.skipif(not MEASURED.exists(), reason="run scripts/tokenise_lines.py --ollama first")
def test_t01_estimate_over_counts_every_measured_tokeniser() -> None:
    data = json.loads(MEASURED.read_text(encoding="utf-8"))
    assert len(data["counts"]) == 4  # qwen3, phi4-mini, llama3.2:3b, gemma3:4b
    for i, (_group, line) in enumerate(data["lines"]):
        for name, counts in data["counts"].items():
            assert estimate_tokens(line) >= counts[i], (name, line)


def test_t02_estimate_is_monotone_and_zero_for_empty() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("a" * 12) == 10
    assert estimate_tokens("a" * 13) == 11
