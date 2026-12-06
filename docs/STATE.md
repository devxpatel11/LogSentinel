# LogSentinel — STATE.md
Last updated: 2026-12-06 (Week 3 D-CHECK: code side done; student D0/D1 open)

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
| B0 | FastAPI skeleton with typed settings | DONE | tests/test_health.py (8 tests: /health, missing setting fails at startup in a real subprocess, JSON log without body, long path, DB down → 503) |
| B1 | Docker Compose stack | DONE | docs/checks/week01.txt: api/db/redis healthy; pgvector 0.8.7 `\dx`; data survives `down`, removed by `down -v`; api runs as uid 10001 |
| B2 | Models and migrations | DONE | migrations/versions/0001_core_tables.py; up → down → up in container and in tests/test_db.py; `alembic check` no drift; docs/DB.md ERD |
| B3 | Continuous integration | DONE | .github/workflows/ci.yml; runs 47627769836 (green), 47627892787 (deliberate red), 47628035367 (green); Python 3.11 + 3.12 |
| B4 | First API and DB tests | DONE | 14 tests pass locally and in CI; coverage 92% (`pytest --cov=app`); mutation check: broken /health → 1 test fails |
| B-CHECK | Week 1 gate | PARTIAL | all executable checks pass (docs/checks/week01.txt); student Explain-Back on volumes, healthchecks, Alembic pending → then `git tag week01-done` |
| C0 | API-key authentication | DONE | tests/test_auth.py (11): valid → 200; missing/empty/unknown/long/revoked → same 401; key absent from logs, tables and a full pg_dump (docs/checks/week02.txt) |
| C1 | Ingest endpoint | DONE | tests/test_ingest.py (21 cases from a 21-row TESTER table): 1,000/1,001 events, 8,192/8,193 bytes, 2 MB with and without Content-Length, duplicate stored once, concurrent duplicates once, 409 on changed payload; baseline 4,888 lines/s (docs/PERFORMANCE.md) |
| C2 | Redaction (L0, student) | NOT STARTED | hook in place: app/core/redact.py is called on every line before storage, currently pass-through (documented gap in docs/SECURITY.md) |
| C3 | Redis rate limiting | DONE | tests/test_ratelimit.py (7): limit+1 → 429 + Retry-After, recovery next window, TTL always set, fail-open/closed; live Redis-stop check in docs/checks/week02.txt |
| C4 | Errors and API contract | DONE | tests/test_errors.py (401/404/405/413/422/429/500 share one shape, no leaks); tests/test_contract.py (openapi.json and API.md match code); docs/API.md |
| C-CHECK | Week 2 gate | PARTIAL | executable checks pass (docs/checks/week02.txt), 62 tests, coverage 96%, CI run 47629127123 green; open: C2 (student), CRITIC reviews of C0/C2/C4 |
| D0 | 50 hand-parsed lines (L0, student) | NOT STARTED | docs/LOGS.md has the 50 HDFS lines with an empty template column and the "three reasons" section |
| D1 | SimpleDrain (L0, student) | NOT STARTED | interface stub app/ml/simple_drain.py; 18 TESTER tests (20 cases) in tests/test_parser.py skip until IMPLEMENTED = True |
| D2 | Grouping accuracy and drain3 comparison | PARTIAL | metric validated on toy example (tests/test_parser_eval.py, 9 pass); drain3: HDFS 0.9975, BGL 0.9685 (docs/LOGS.md, reports/parsing/); drain3 error analysis of 10 messages; own-parser rows wait for D1 |
| D3 | Parser interface and persistence | DONE | app/ml/parser.py (LogParser, Drain3Parser, OwnParser), app/db/template_store.py, migration 0003; restart-and-reparse test passes for drain3 (own runs after D1); PARSER setting switches implementation |
| D-CHECK | Week 3 gate | PARTIAL | docs/checks/week03.txt: 79 passed, 20 skipped (student parser), coverage 94%; open: D0, D1, own-parser accuracy and error analysis, Explain-Back on tree routing and threshold |

## Current week
Weeks 1–3 (codes B, C, D) complete on the code side (calendar 14 Dec 2026 – 3 Jan 2027; done early on 6 Dec). Student items open: Week 0 (A2–A5), C2, D0, D1, Explain-Backs. Next: student L0 work, then Week 4 (E).

## Key measured numbers (update as they appear)
- HDFS lines: 11,175,629 verified (A3); 575,061 blocks, 2.93% anomalous
- BGL lines: 4,747,963 verified (A3); 7.34% alert lines
- llama3.2:3b on CPU: 14.6 tokens/s generation, 115 tokens/s prompt, 2.6 GB loaded (A2)
- 16 GB model set smoke test (docs/HARDWARE.md): gen tok/s llama3.2:3b 14.8, phi4-mini 12.8, qwen3:4b 11.4, gemma3:4b 11.2, qwen3:8b 6.0 (5.95 GB); all returned valid JSON; nomic-embed-text 768 dims
- Parser grouping accuracy HDFS 2k: own = ? (D1), drain3 = 0.9975 (16 vs 14 templates); BGL 2k: own = ?, drain3 = 0.9685 (105 vs 120)
- drain3 throughput on 100,000 raw lines: HDFS 23,774 lines/s, BGL 17,053 lines/s
- Best baseline test F1 (95% CI): ?
- LSTM test F1 mean ± spread (3 seeds): ?
- Schema-valid rate per LLM role: ?
- RCA top-1 / top-3 on 24 test incidents (Wilson CI): ?
- Ingest throughput, p95 ack latency: 4,888 lines/s single client, p95 71 ms (C1 baseline, docs/PERFORMANCE.md)
- Test coverage: 92% (Week 1), 96% (Week 2, 62 tests), 94% (Week 3, 79 passed + 20 skipped student-parser tests)

## Decisions (date, decision, reason)
- 2026-12-05: Hardware is 16 GB RAM, CPU-only (i7-13700H, Intel Iris Xe) → 16 GB model set (Part 4), CPU inference.
- 2026-12-05: No paid API keys anywhere in the project (owner's constraint); all runtime LLMs local via Ollama.
- 2026-12-06: Owner asked to finish Weeks 1–3 in one go; Claude Code writes L1/L2 code (owner's explicit override of "before your own attempt"), L0 tasks (C2, D0, D1) stay student-written. Owner must Explain-Back every L1/L2 file.
- 2026-12-06: Postgres image pinned to pgvector/pgvector:0.8.7-pg19-trixie (README tag pg19-trixie); volume mounted at /var/lib/postgresql (Postgres 18+ layout).
- 2026-12-06: Alembic scripts live in migrations/ (not alembic/) so the folder never shadows the alembic package.
- 2026-12-06: Local URLs use 127.0.0.1, not localhost: on this Windows/Docker setup localhost tries ::1 first and the connection hangs; engines also get connect_timeout.
- 2026-12-06: Ingest status codes: 413 for body > 2 MB (transport level), 422 for > 1,000 events / line > 8 KB / naive or future timestamps (field validation), 400 for undecodable bodies, 409 for a reused key with a different payload. Idempotency via ingest_batches(source_id, idempotency_key) plus a per-event key '<batch key>:<position>'.
- 2026-12-06: Rate limiter fails OPEN when Redis is down (RATE_LIMIT_FAIL_OPEN=true): losing logs during an incident is worse than briefly unthrottled authenticated clients.
- 2026-12-06: C2 stays the student's (L0); the masterbook allows moving C2/C3 to the Week 4 buffer in this holiday week → C2 deadline: Week 4 buffer.
- 2026-12-06: PARSER default = drain3 until the student's SimpleDrain exists; revisit after D2 (masterbook: if own is far below drain3, keep drain3 as pipeline default and own as learning artefact).
- 2026-12-06: Template IDs = templates.id keyed by (parser, cluster_id); text updated in place as clusters generalise; parser snapshots in parser_state via checkpoint(). Both parsers use the same masks (app/ml/masking.py) for a fair comparison.
- 2026-12-06: Parser tests use generated HDFS-shaped lines so CI needs no LogHub data (raw logs are never committed).
- 2026-12-06: CI tests Python 3.11 (Docker image) and 3.12 (laptop) for compatibility; DB tests fail (not skip) in CI when Postgres is missing.

## Open risks (trigger, mitigation)
- qwen3:8b (DETECTIVE) needs ~6 GB; with ~2.5 GB free it pages (6 tok/s, 17 s load) → stop Docker/close apps for LLM runs; fallback qwen3:4b already installed.
- Redaction not active until C2 is written → do not ingest real personal data; SECURITY.md states the gap.
- `.gitignore` ignores /data/ (a junction to C:\Users\devpa\LogSentinelData), so the planned data/runbooks/ (Week 11) cannot be re-included → keep runbooks in a tracked folder (e.g. docs/runbooks/) or change the ignore rule then.
- Low free RAM at idle (0.9 GB of 15.7 GB measured) → close other apps / limit Docker (WSL) memory before running LLMs; re-measure in A2.
- Repository lives inside OneDrive → raw data stored at C:\Users\devpa\LogSentinelData and linked as `data` junction (not synced).

## Blockers
- none

## Next 3 actions (with deadlines)
1. Student: finish Week 0 (A2/A3 sentences, A4 calibration, A5 self-diagnostic), tag week00-done — Sun 13 Dec 2026
2. Student: Explain-Back on all Week 1–3 L1/L2 files (start with config.py, docker-compose.yml, migrations, ingest.py, ratelimit.py, parser.py); tag week01-done and week02-done when ≥ 4/5 — Sun 20 Dec 2026
3. Student (L0): D0 hand-parse, D1 SimpleDrain until tests/test_parser.py passes, then own-parser rows in docs/LOGS.md; C2 redaction in the Week 4 buffer — D1 by Tue 29 Dec 2026, C2 by Week 4 buffer
