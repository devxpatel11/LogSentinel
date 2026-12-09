# Runtime models and licences (J2)

The four LLM roles plus the embedding model, as installed with Ollama on the development laptop
(16 GB class, CPU only). Facts below were read from the local model files with
`ollama show <tag>` and `ollama show --license <tag>` on 2026-12-08, not copied from memory.
Settings per role: [configs/models.yaml](../configs/models.yaml); measured speed, RAM and
reliability: [LLM_BENCH.md](LLM_BENCH.md).

| Role | Ollama tag | Family / params | Quantisation | Max context | Licence |
|---|---|---|---|---|---|
| SCOUT (triage) | `llama3.2:3b` | Llama, 3.2B | Q4_K_M | 131,072 | Llama 3.2 Community License + Acceptable Use Policy |
| DETECTIVE (hypotheses) | `qwen3:8b` | Qwen3, 8.2B | Q4_K_M | 40,960 | Apache 2.0 |
| JUDGE (checker) | `gemma3:4b` | Gemma 3, 3.9B | Q4_K_M | 131,072 | Gemma Terms of Use + Prohibited Use Policy |
| SCRIBE (report) | `phi4-mini` | Phi-3 architecture (Phi-4-mini), 3.8B | Q4_K_M | 131,072 | MIT |
| Embeddings (RAG) | `nomic-embed-text` | nomic-bert, 137M, 768-dim | F16 | 2,048 | Apache 2.0 |
| Development agents only | `qwen3:4b` | Qwen3, 4B | Q4_K_M | — | Apache 2.0 |

Why this set: masterbook Part 4, 16 GB column. JUDGE is from a different family than DETECTIVE
so the checker is less likely to share the analyst's mistakes (an engineering judgement, tested
in Week 12). Alternatives allowed by Part 4 and kept installed: `phi4-mini` as JUDGE,
`llama3.2:3b` as SCRIBE; J3 decides with measured numbers.

## What each licence means for this project

LogSentinel is a self-hosted student project: it runs the models locally, does not redistribute
model weights, and does not offer a model as a service to others.

* **Llama 3.2 Community License (Meta).** Use and modification allowed; redistributing the model
  or a derivative requires shipping the licence and showing "Built with Llama"; a separate
  licence is needed above 700 million monthly active users; use must follow the Acceptable Use
  Policy. Our use (local inference, weights not shipped) needs only that the README credits
  Llama and that the use stays within the policy.
* **Apache 2.0 (Qwen3, nomic-embed-text).** Permissive: use, modify, redistribute, including
  commercially; keep the licence and notices; includes a patent grant.
* **Gemma Terms of Use (Google).** Use allowed subject to the Gemma Prohibited Use Policy
  (incorporated by reference); redistribution must pass the same restrictions on. Log analysis
  for operations is not a prohibited use.
* **MIT (Phi-4-mini).** Permissive: keep the copyright and licence notice.

## Not used

* Hosted APIs: no paid keys anywhere (project rule). LiteLLM could route to a hosted model, but
  `configs/models.yaml` validates that every role is `ollama_chat/...`.
* Hugging Face repositories of Llama 3.2 and Gemma 3 are gated (licence acceptance), so the J0
  token counts for those two come from Ollama; Qwen3 and Phi-4-mini tokenizers are downloaded
  directly (not gated).

## Client library pin

`litellm==1.112.3` (pyproject extra `llm`). LiteLLM releases 1.82.7 and 1.82.8 on PyPI were
compromised in a supply-chain attack (malicious code in the published package), so the version is
pinned exactly instead of `>=`. Before upgrading: read the release notes, check that the release
is not yanked or flagged, and run the mocked client tests (`tests/test_llm_client.py`) and
`scripts/llm_smoke.py`.
