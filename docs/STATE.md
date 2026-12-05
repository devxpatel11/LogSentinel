# LogSentinel — STATE.md
Last updated: 2026-12-06 (Week 0, A-CHECK in progress)

## Current status
| Code | Task | Status (DONE/PARTIAL/BLOCKED/NOT STARTED) | Evidence (file, command, test) |
|------|------|------|------|
| A0 | Toolchain | DONE | docs/checks/week00.txt: python, git, docker hello-world, compose, ollama list all succeed; docs/HARDWARE.md |
| A1 | Repository skeleton and memory files | DONE | `pytest -q` → 1 passed; `ruff check .` clean; .venv/.env/data not tracked |
| A2 | Hardware and one local model | PARTIAL | docs/HARDWARE.md (≥ 6 measured values; llama3.2:3b 14.6 tok/s); student's "why run 2 was faster" sentence + Explain-Back pending |
| A3 | Dataset licence and download | PARTIAL | scripts/verify_data.py → PASS; HDFS 11,175,629 and BGL 4,747,963 lines; docs/data.sha256 verifies; student's licence paragraph in docs/DATA.md pending |
| A4 | Five development agents | PARTIAL | docs/agents/*.md cards saved; calibration (fresh session per agent) not yet run → docs/agents/CALIBRATION.md |
| A5 | Baseline and learning gaps (L0, student only) | NOT STARTED | template docs/LEARNING_LOG.md |
| A-CHECK | Week 0 gate | PARTIAL | executable checks pass (docs/checks/week00.txt); waiting on A4 calibration and A5 |

## Current week
Week 0 (code A): toolchain, repository, data licence, agents. Planned hours: 12–14. Spent: —.

## Key measured numbers (update as they appear)
- HDFS lines: 11,175,629 verified (A3); 575,061 blocks, 2.93% anomalous
- BGL lines: 4,747,963 verified (A3); 7.34% alert lines
- llama3.2:3b on CPU: 14.6 tokens/s generation, 115 tokens/s prompt, 2.6 GB loaded (A2)
- Parser grouping accuracy HDFS 2k: own = ?, drain3 = ?
- Best baseline test F1 (95% CI): ?
- LSTM test F1 mean ± spread (3 seeds): ?
- Schema-valid rate per LLM role: ?
- RCA top-1 / top-3 on 24 test incidents (Wilson CI): ?
- Ingest throughput, p95 ack latency: ?

## Decisions (date, decision, reason)
- 2026-12-05: Hardware is 16 GB RAM, CPU-only (i7-13700H, Intel Iris Xe) → 16 GB model set (Part 4), CPU inference.
- 2026-12-05: No paid API keys anywhere in the project (owner's constraint); all runtime LLMs local via Ollama.

## Open risks (trigger, mitigation)
- Low free RAM at idle (0.9 GB of 15.7 GB measured) → close other apps / limit Docker (WSL) memory before running LLMs; re-measure in A2.
- Repository lives inside OneDrive → raw data stored at C:\Users\devpa\LogSentinelData and linked as `data` junction (not synced).

## Blockers
- none

## Next 3 actions (with deadlines)
1. Student: A4 calibration of the five agents, record in docs/agents/CALIBRATION.md — Fri 11 Dec 2026
2. Student: A5 self-diagnostic + MENTOR quiz in docs/LEARNING_LOG.md — Sat 12 Dec 2026
3. Student: A2/A3 own-words sentences; then A-CHECK, tag week00-done — Sun 13 Dec 2026
