# Testing: coverage, flaky tests and test quality (Week 15, P4)

Measured on 2026-12-22 on the reference laptop (Windows 11, i7-13700H, 16 GB, CPU only) against
the Docker Compose Postgres and Redis.

## How to run

```
pytest -q --cov=app                      # the whole suite, about 2 minutes
RUN_LLM_TESTS=1 pytest tests/test_injection.py tests/test_injection_e2e.py   # real models, ~1.5 h
```

Tests that need something the default run does not have are skipped with a reason, never failed:
20 need Ollama (`RUN_LLM_TESTS=1`) and 1 needs `fork` (POSIX; it runs in CI on Linux). Known
limits are `xfail` with the reason in the marker: 7 redaction gaps (docs/SECURITY.md) and 1 LSTM
limit (docs/LSTM.md, H4).

## Coverage

| Measurement | Statements | Missed | Coverage | Tests |
|---|---|---|---|---|
| start of P4 | 4,332 | 280 | 94% | 533 passed |
| end of P4 | 4,332 | 158 | 96% (96.4) | 552 passed |

Full table: `reports/coverage/week15.txt`. Coverage says which lines ran during the tests, not
whether a test would notice if they were wrong; that is what the mutation checks below are for.

**Added in P4 for the most important uncovered error-handling and orchestrator branches:**

| Module (before -> after) | Why it mattered | New tests |
|---|---|---|
| `app/orchestrator/sweeper.py` (0% -> 100%) | the only way a lost or orphaned analysis job comes back (the worker-kill chaos test waited 30 min for it) | `tests/test_incident_sweeper.py` S01, S04 |
| `app/orchestrator/jobs.py` (82% -> 96%) | enqueue failure must be logged, not raised; analysis must run when the runbook index is missing | S02, S03, S05 |
| `app/incidents/live.py` (84% -> 96%) | the detection thread that stalled for good before the bind-parameter fix: a failing pass must not end it; settings must reach it | `test_detection_thread_survives_a_failing_pass_and_passes_its_settings` |
| `app/workers/main.py` (0% -> 83%) | the process entry point: which queue it serves, which background threads it starts | `tests/test_worker_main.py` M01-M03 |
| `app/rag/embed.py` (32% -> 100%) | Ollama down, a wrong model (wrong vector size) or a malformed answer must become `EmbeddingError` (the API answers 503) | `tests/test_embed.py` E01-E04 |
| `app/workers/queue.py` (83% -> 92%) | Redis failing at the enqueue itself (worker sweeper; API with the breaker still closed) | `tests/test_worker.py::test_w15_redis_error_during_enqueue` |
| `app/web/routes.py` (94% -> 96%) | a correctly signed session cookie must be refused after it expires and as soon as its API key is revoked | `tests/test_incidents_api.py::test_ui_session_expires_and_dies_with_a_revoked_key` |

**Critical modules still below 90%, and why:**

- `app/db/session.py` (61%): the production engine and session factory. Tests bind their own
  engine to the test database, so `get_engine`, `get_db` and the after-fork hook do not run in
  the suite. The fork hook has its own test (`tests/test_db.py`, POSIX only, runs in CI); the
  rest runs in every container (the Week 15 load and chaos tests used it for hours).
- `app/rag/incident.py` (84%), `app/rag/retrievers.py` (82%): the missed lines load the runbook
  index from the database or a file and call Ollama for the query vector; tests inject vectors.
  They run in the real-model injection tests and the Week 10 retrieval evaluation.
- `app/workers/main.py` (83%): what is left is the model preload (needs registered models) and
  the wait-for-Redis loop at start-up.
- `app/llm/tokens.py` (86%), `app/ml/nn/torch_mlp.py` (89%): fall-backs when a tokenizer or a
  thread setting is unavailable.

## Flaky tests

The whole suite was run five times in a row twice: once after the first new tests (543 passed,
21 skipped, 8 xfailed each time) and again after all of them (552 passed, 21 skipped, 8
xfailed each time). No test failed in any run, so nothing was quarantined. Run times:
first five 134, 102, 100, 100, 99 s; final five 136 (with coverage), 99, 103, 101, 102 s.

## Mutation checks: would the tests catch a bug?

Each row is a small deliberate bug inserted into the code (then removed); the tests must fail.
Script: insert the change, run the named tests, restore the file byte for byte (checked).

| # | Deliberate bug | Caught by |
|---|---|---|
| 1 | sweeper treats a live analysis as lost (uses the 2-minute age for `analysing`) | S01 |
| 2 | `enqueue_analysis` lets a Redis error escape | S03 |
| 3 | sweeper loop not guarded (one DB error ends it) | S04 |
| 4 | analysis job enqueued without its retry | S02 |
| 5 | detection loop not guarded | live-incidents thread test |
| 6 | per-source cap not passed to the detection pass | live-incidents thread test |
| 7 | analysis enqueued even when `ANALYSIS_ENABLED=false` | live-incidents thread test |
| 8 | worker serves the wrong queue | M01 |
| 9 | batch sweeper loop not guarded | M03 |
| 10 | embedding size not checked | E04 |
| 11 | malformed Ollama answer not turned into `EmbeddingError` | E03 |
| 12 | Redis failure at enqueue not reported to the breaker | W15 [api] |
| 13 | Redis error at enqueue escapes | W15 [worker] |
| 14 | session expiry not checked | session expiry/revocation test |
| 15 | session of a revoked API key accepted | session expiry/revocation test |

Earlier Week 15 fixes were mutation-checked the same way when they were written (fencing after a
clock-jump reclaim, the per-source cap, the bind-parameter fix, cookie flags and logout CSRF;
docs/RELIABILITY.md, docs/SECURITY.md).

## CRITIC test-quality review

Input: the coverage table and five representative tests (concurrent duplicate ingest, clock-jump
reclaim, per-source cap, UI cookie/headers/CSRF, injection input path). Local model qwen3:8b,
verbatim output in `docs/agents/reviews/week15_p4_critic_tests.md`. Verdict: APPROVE WITH
CHANGES.

**The three deliberate bugs it proposed, inserted into the code** (its bug 1 described changing
the test itself; the matching production bug is a duplicate batch insert without conflict
handling):

| CRITIC bug | Inserted as | Result |
|---|---|---|
| 1. race between duplicate batches | `ingest_batches` insert without `ON CONFLICT DO NOTHING` | caught by `test_duplicate_batch_stored_once` and, run alone, `test_concurrent_duplicates_stored_once` |
| 2. older analysis result overwrites the newer one | `save_outcome` without the `status = 'analysing'` guard | caught by `test_o20_clock_jump_reclaim_never_overwrites_the_newer_result` |
| 3. per-source check removed | `if True:` instead of the cap test | caught by `test_one_source_cannot_fill_the_analysis_queue` |

**Triage of its findings:**

| # | Finding | Decision |
|---|---|---|
| 1 | `db/session.py` 61% | accepted as explained above (production wiring; runs in every container) |
| 2-3 | `rag/incident.py`, `rag/retrievers.py` below 85% | accepted: the missed lines are loaders and the Ollama call, covered by the real-model runs |
| 4 | `web/routes.py` 94% "low" | partly fixed: while checking it we found that session expiry and a revoked key's live session were never tested; test added (mutation rows 14-15). The rest is the Redis-down fall-back for the shared UI secret and a malformed-but-signed cookie |
| 5 | `workers/queue.py` 83% | fixed: the Redis-error branch at enqueue was never run (in the API the limiter trips the breaker first); W15 added |
| 6 | concurrent duplicate test "only asserts status codes and counts" | rejected: it also asserts both replies are identical (same batch id) and exactly 200 events and 1 batch stored; it caught bug 1 |
| 7 | clock-jump test "no assertions on specific data" | rejected: it asserts the stored status and analysis version, contiguous trace numbers and the exact trace; it caught bug 2 |
| 8 | per-source test "only asserts counts" | rejected: per-source counts are the behaviour under test; it caught bug 3 |
| 9 | cookie test "could miss CSRF" | rejected: it checks logout with no token and a wrong token (403, session kept); feedback-form CSRF has its own tests in the same file |
| 10 | input-path test "could miss injection handling" | noted: base cases only by design; the hand-written evasions are a separate test (`test_red_team_cases_known_behaviour`) with 3/10 known misses disclosed in docs/SECURITY.md |

## Code cleanup

- `ruff check .` and `ruff format --check .`: clean (334 files at the start of P4).
- No `TODO`, `FIXME` or `XXX` left in `app/`, `ml/`, `scripts/` or `tests/`.
- Every module in `app/`, `ml/` and `scripts/` has a module docstring (checked with `ast`).
