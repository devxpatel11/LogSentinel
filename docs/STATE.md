# LogSentinel — STATE.md
Last updated: 2026-12-05 (Week 0, task A1)

## Current status
| Code | Task | Status (DONE/PARTIAL/BLOCKED/NOT STARTED) | Evidence (file, command, test) |
|------|------|------|------|
| A0 | Toolchain | PARTIAL | Python 3.12.4, Git 2.56.0, Docker 29.10.1, Compose v5.8.1 verified; Ollama being installed |
| A1 | Repository skeleton and memory files | PARTIAL | layout, README, STATE.md, pyproject, placeholder test created; `pytest -q` result pending |
| A2 | Hardware and one local model | NOT STARTED | |
| A3 | Dataset licence and download | NOT STARTED | |
| A4 | Five development agents | NOT STARTED | |
| A5 | Baseline and learning gaps (L0, student only) | NOT STARTED | |

## Current week
Week 0 (code A): toolchain, repository, data licence, agents. Planned hours: 12–14. Spent: —.

## Key measured numbers (update as they appear)
- HDFS lines: ? (expected 11,175,629) (A3)
- BGL lines: ? (expected 4,747,963) (A3)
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
- Repository lives inside OneDrive → keep large raw datasets out of OneDrive sync (see docs/DATA.md).

## Blockers
- none

## Next 3 actions (with deadlines)
1. Finish A0 (Ollama installed, `ollama list` works) — Mon 7 Dec 2026
2. A2 hardware and tokens-per-second measurement — Wed 9 Dec 2026
3. A3 download and verify HDFS_v1 and BGL — Thu 10 Dec 2026
