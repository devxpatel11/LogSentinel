# Hardware and toolchain (A0, A2)

Measured 2026-12-05/06 on the development laptop (Windows 11 Home 10.0.26300).

## Toolchain (A0)

| Tool | Version | Verification command |
|------|------|------|
| Python (system) | 3.12.4 | `python --version` |
| Python (.venv) | 3.12.4 | `.venv\Scripts\python --version` |
| Git | 2.56.0.windows.4 | `git --version` |
| Docker | 29.10.1 (build c48360f) | `docker --version`; `docker run hello-world` pulled and ran |
| Docker Compose | v5.8.1 | `docker compose version` |
| Ollama | 0.40.21 | `ollama --version`; `ollama list` shows `llama3.2:3b  a80c4f17acd5  2.0 GB` |
| pytest / ruff | from `pip install -e ".[dev]"` | `pytest -q` → 1 passed; `ruff check .` → All checks passed |

Note: Ollama installs to `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`; open a new terminal so it is on PATH.

## Hardware (A2)

| Metric | Value | How measured |
|------|------|------|
| Total RAM | 15.7 GB | `Win32_ComputerSystem.TotalPhysicalMemory` |
| Free RAM at idle | 0.9–3.7 GB (varies with open apps) | `Win32_OperatingSystem.FreePhysicalMemory`, two readings |
| CPU | Intel Core i7-13700H, 14 cores / 20 threads | `Win32_Processor` |
| GPU | Intel Iris Xe (integrated, no CUDA) | `Win32_VideoController` |
| Free disk (C:) | 121.2 GB | `Get-PSDrive C` |
| llama3.2:3b size in RAM | 2.6 GB, 100% CPU, context 4096 | `ollama ps` while loaded |
| Free RAM drop when model loaded | 3.73 → 1.44 GB (≈ 2.3 GB) | free RAM before/after first run; `llama-server` process working set 2,476 MB |
| Run 1 (cold): load duration | 3.97 s | `ollama run llama3.2:3b --verbose` |
| Run 1: prompt eval rate | 114.6 tokens/s (38 tokens) | same |
| Run 1: generation (eval) rate | **14.55 tokens/s** (184 tokens) | same |
| Run 2 (warm): load duration | 0.007 s | same prompt again |
| Run 2: generation (eval) rate | **14.64 tokens/s** (187 tokens) | same |
| Run 2: total duration | 12.9 s (run 1: 17.0 s) | same |

Prompt used for both runs: "In about 150 words, explain what a log file is."
Run 2 reported "prompt eval rate 12.96 tokens/s" with an eval duration of only 77 ms; most of the
prompt was likely reused from the cache, so that rate is not comparable to run 1.

Why was run 2 faster? (A2 step 3):
Run 2 was faster (12.9 s vs 17.0 s) only because the model was already in RAM (load 3.97 s → 0.007 s)
and Ollama reused the cached prompt tokens; the generation rate itself did not change (14.55 vs
14.64 tokens/s), because each new token still needs one full pass over all 3B weights, which is
limited by memory bandwidth, not by anything a warm start can skip.

## Decision

Decision: **16 GB model set (Part 4)** — CPU-only. Expect roughly 15 tokens/s for 3–4B models and
fewer for 8B (measure qwen3:8b in J3 before relying on it). Memory pressure is real (Windows memory
compression ≈ 2.2 GB while the model was loaded), so close heavy apps before LLM work and keep
`keep_alive` short so models unload between roles. Re-check whether qwen3:8b fits in J3; fall back to
qwen3:4b (8 GB set) for DETECTIVE if it swaps.

## 16 GB model set: installed and smoke-tested (2026-12-06)

One log-triage prompt asking for JSON (`format: json`, temperature 0, `num_predict` 120), via the
Ollama API on 127.0.0.1:11434, CPU only, one model at a time (`keep_alive=0` between models).
qwen3 models were called with `think: false`.

| Model | Planned role | Load s | Prompt tok/s | Gen tok/s | RAM loaded | Valid JSON | Licence (`ollama show --license`) |
|------|------|------|------|------|------|------|------|
| llama3.2:3b | SCOUT; SCRIBE option | 6.54 | 87.8 | 14.8 | 2.57 GB | yes | Llama 3.2 Community License |
| qwen3:8b | DETECTIVE | 17.14 | 22.8 | 6.0 | 5.95 GB | yes | Apache 2.0 |
| qwen3:4b | DETECTIVE fallback | 6.09 | 65.4 | 11.4 | 3.19 GB | yes | Apache 2.0 |
| gemma3:4b | JUDGE | 8.36 | 67.5 | 11.2 | 2.89 GB | yes | Gemma Terms of Use |
| phi4-mini | JUDGE alt. / SCRIBE | 5.80 | 66.5 | 12.8 | 3.11 GB | yes | MIT |
| nomic-embed-text | embeddings | — | — | 768-dim vector | 0.39 GB | n/a | Apache 2.0 |

qwen3:8b started with only 2.56 GB free RAM, so Windows paged memory (slow load, 6 tok/s). Decision
stands (16 GB set) but qwen3:4b is installed as the DETECTIVE fallback; re-measure in J3 with
Docker stopped and browsers closed.
