# Milestone audit 1 — TESTER (local model, verbatim)

Run: {"model": "qwen3:4b", "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 1500}, "prompt_tokens": 13033, "output_tokens": 1500, "seconds": 1177}

## Prompt (task part; the evidence pack is built by the audit script)

TASK: List what is not yet covered by executable tests for Weeks 1–4.
INPUT: The same evidence pack as CRITIC (below).
CONSTRAINTS: Gap table: requirement, existing test (or none), proposed test, effort. Do not repeat existing tests. Highlight claims supported only by opinion. State the rejection condition for Phase 1.
OUTPUT: gap table and rejection condition.
DONE-WHEN: the top five gaps are scheduled or closed.

## Output

We are given the README, STATE.md, and the weekly check outputs (week00.txt to week04.txt) for LogSentinel. The task is to list what is not yet covered by executable tests for Weeks 1-4.

We are to create a gap table with columns: requirement, existing test (or none), proposed test, effort. We must not repeat existing tests. We must highlight claims supported only by opinion. We must state the rejection condition for Phase 1 (which is the top five gaps).

The evidence pack includes the weekly check outputs and the architecture notes.

First, let's understand what we have covered by tests (from the list of tests and the weekly check outputs):

From the "List of tests" section and the weekly check outputs:

- Week 0: 
  - `pytest -q` passed (1 test)
  - `ruff check` passed
  - Data verification (HDFS and BGL lines, SHA256 checks)

- Week 1 (B-CHECK):
  - Docker Compose stack up (api, db, redis)
  - Health check endpoint works
  - Alembic migrations (up and down) work
  - 14 tests pass locally and in CI (coverage 92%)

- Week 2 (C-CHECK):
  - API key authentication (11 tests)
  - Ingest endpoint (21 tests from a 21-row TESTER table)
  - Redaction (30-line table 0 FP / 0 FN + CRITIC attack set, 52 passed, 7 strict xfails)
  - Redis rate limiting (7 tests)
  - Errors and API contract (401/404/405/413/422/429/500 share one shape, no leaks)
  - API contract (openapi.json and API.md match code)

- Week 3 (D-CHECK):
  - Parser tests (18 tests for SimpleDrain, but D1 is student-written so they are skipped until D1 is done)
  - Parser evaluation (drain3 on HDFS and BGL, 2000 lines)
  - Restart-and-reparse integration test (Postgres) + migrations (0003)

- Week 4 (E-CHECK):
  - 228 passed tests (with 1 skipped and 7 xfailed)
  - Chaos tests (worker kill and Redis restart) for 50,000 lines

Now, we need to identify what is not yet covered by executable tests for Weeks 1-4.

We look at the STATE.md and the weekly check outputs to see what is missing.

From the STATE.md:

- A0: Toolchain -> DONE
- A1: Repository skeleton and memory files -> DONE
- A2: Hardware and one local model -> DONE (Explain-Back pending)
- A3: Dataset licence and download -> DONE (Explain-Back pending)
- A4: Five development agents -> DONE
- A-CHECK: Week 0 gate -> PARTIAL (but we have the checks)

- B0: FastAPI skeleton with typed settings -> DONE
- B1: Docker Compose stack -> DONE
- B2: Models and migrations -> DONE
- B3: Continuous integration -> DONE
- B4: First API and DB tests -> DONE

- C0: API-key authentication -> DONE
- C1: Ingest endpoint -> DONE
- C2: Redaction -> DONE (Explain-Back pending)
- C3: Redis rate limiting -> DONE
- C4: Errors and API contract -> DONE

- D0: 50 hand-parsed lines -> DONE (Explain-Back pending)
- D1: SimpleDrain -> DONE (Explain-Back pending)
- D2: Grouping accuracy and drain3 comparison -> DONE
- D3: Parser interface and persistence -> DONE

- E0: Redis queue and worker -> DONE
- E1: Sessions -> DONE
- E2: Features and chronological splits -> DONE
- E3: Chaos test -> DONE
- E4: Audit 1 -> DONE

The E-CHECK (Week 4 gate) is partial but the evidence shows that the chaos tests passed (so E3 is done).

Now, what is missing?

We look at the weekly check outputs and the test list to see what tests are not passed or not implemented.

From the test list:

- `test_parser.py` (18 tests) for D1 (SimpleDrain) is skipped until D1 is done (student task). So in Week 3, the tests for SimpleDrain were skipped (as per the output: "SKIPPED [1] tests\test_parser_interface.py:89: D1 (student) not implemented yet"). So D1 is not yet covered by tests? But note: D1 is a student task and the tests are written by the student. However, the requirement for D1 is that the student writes SimpleDrain and then the tests pass.

But the problem says: "List what is not yet covered by executable tests for Weeks 1–4". So we are looking for requirements that have no executable test (or the test is not passing) for Weeks 1-4.

We note that the E-CHECK (Week 4) passed 228 tests (with 1 skipped and 7 xfailed). The 7 xfailed are likely due to the student tasks that are not yet done (like D1) but the E-CHECK is for Week 4 and D1 is a Week 3 task (D1: SimpleDrain).

Let's go through the requirements and see what tests are missing.

We'll focus on the requirements that are marked as "DONE" in STATE.md but might not have tests? Actually, the STATE.md says "DONE" for the code, but the tests might be incomplete.

Alternatively, we can look for requirements that are not yet tested (i.e., the test is not written or not passed).

From the weekly check outputs:

- Week 0: All tests passed (1 test for pytest)
- Week 1: 14 tests passed (B4)
- Week 2: 62 tests passed (C0, C1, C2, C3, C4)
- Week 3: 9 tests passed for parser (D2) and 2 skipped (D1 not implemented)
- Week 4: 228 tests passed (with 1 skipped and 7 xfailed)

The gaps are the requirements that do not have an executable test (or the test is not passing) for Weeks 1-4.

We are to list the top five gaps.

Let's consider the following:

1. **D1: SimpleDrain** (student task) - The tests for SimpleDrain are written but not implemented (so the tests are not passing). However, the requirement is that the student writes SimpleDrain and then the tests pass. The evidence shows that in Week 3, the tests for SimpleDrain were skipped (because D1 is not implemented). So the test is not yet
