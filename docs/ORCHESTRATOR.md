# Orchestrator — four agents as one state machine (Week 12, M0–M2)

One incident goes through local models in a fixed order, controlled by plain Python
(`app/orchestrator/machine.py`, no agent framework). The models never decide what happens next:
code does, from validated outputs.

> **Week 12 gate decision (docs/GATE_W12.md):** SCRIBE was valid in only 16 of 29 end-to-end runs
> (55%, 95% Wilson [38%, 72%]), below the 90% kill line. The runtime pipeline is therefore
> **SCOUT → DETECTIVE → JUDGE**, and the REPORT step builds the report by code from the verified
> facts (`code_report`, `report_source = "deterministic"`). SCRIBE stays in the code behind a
> switch (`Deps(use_scribe=True)`, worker setting `SCRIBE_ENABLED=true`) for experiments only.

```
          SCOUT                DETECTIVE (+ runbooks)          JUDGE (per claim)   code (SCRIBE off)
(start) ─► TRIAGE ──────────► ANALYSE ──────────────────────► VERIFY ────────────────► REPORT ─► DONE
             │                  │  ▲   no valid answer ──────────────────────────────►   │
             │                  │  └── all claims rejected (≤ 2 more rounds) ──┘         │
             └──────────────────┴────────────── FALLBACK ◄── timeout / Ollama down / error┘
```

## States and allowed transitions

| From | To | When |
|---|---|---|
| (start) | TRIAGE | always |
| TRIAGE | ANALYSE | SCOUT returned a category (or its deterministic fallback) |
| ANALYSE | VERIFY | DETECTIVE returned 1–3 hypotheses that pass the citation checker |
| ANALYSE | REPORT | DETECTIVE gave no valid answer after 2 retries ("no verified cause") |
| VERIFY | ANALYSE | JUDGE rejected **every** hypothesis and fewer than 2 extra rounds were used; DETECTIVE gets the verdict reasons as feedback |
| VERIFY | REPORT | at least one hypothesis kept, or the extra rounds are used up |
| REPORT | DONE | the report was built by code (default), or, with SCRIBE switched on, SCRIBE's report passed its checks or the code-built report replaced it |
| any non-final | FALLBACK | Ollama unreachable or timed out, the incident deadline passed, a bad request, or any unexpected error |

Any other transition raises `IllegalTransition` (test O11). DONE and FALLBACK are final. Every
transition is recorded: in Postgres (`incident_events`, one ordered row per step, unique
`(incident_id, seq)`) or in memory (`ListRecorder`) for scripts and tests.

## Why it cannot loop or hang

- **Bounded rounds**: at most 2 extra DETECTIVE rounds after a full JUDGE rejection.
- **Bounded retries inside each agent**: SCOUT, DETECTIVE and JUDGE retry an invalid answer at
  most twice (with the error appended); SCRIBE once, then a report built by code.
- **One deadline per incident** (`incident_timeout_s` = 900 s): checked before every step and
  passed to every model call as its timeout cap.
- **Timeouts free the model**: a client timeout does not stop the generation inside Ollama (Week 9:
  one stalled call kept the model busy for an hour). The LLM client therefore unloads the model
  (`keep_alive: 0`, what `ollama stop` does) before retrying (`unload_model`, tests L14–L15).

## The roles (SCRIBE off at runtime since the Week 12 gate)

| Role | Model | Sees | Returns | Checked by code |
|---|---|---|---|---|
| SCOUT | llama3.2:3b | the evidence bundle (≤ 40 lines, ≤ 1,500 tokens) | category, needs_analysis, key line ids | schema; line ids exist; `security_suspected` needs auth evidence |
| DETECTIVE | qwen3:8b (think off) | bundle, SCOUT's category, ≤ 3 runbook chunks above the cut-off | 1–3 hypotheses: cause, cited lines, runbook ids, confidence | schema; citation checker (lines exist, not withheld, runbook ids were given, no duplicates) |
| JUDGE | gemma3:4b (other family) | **one** cause sentence + **only** the lines it cites | supported / partial / unsupported + reason | schema; no valid verdict → treated as unsupported |
| SCRIBE (off by default) | phi4-mini | kept hypotheses, their lines, the runbook text | Markdown report (5 sections, ≤ 250 words) | fact checker: every number, time and quoted token must appear in the input |
| report (default) | none: code | the same verified facts | the same 5 sections, built by `code_report` | nothing to check: every value is copied from validated outputs |

Aggregation is deterministic (`app/llm/judge.py`): keep `supported`, keep `partial` marked as
partial, drop `unsupported`. Severity and title are set by code from the anomaly score and the
number of sessions, never by a model.

## Failure behaviour

FALLBACK writes a deterministic summary (time window, sessions, top templates, max score) and sets
`llm_status = "unavailable"`. Whatever the agents produced before the failure is kept for
inspection but is never shown as a verified cause. The web interface shows a banner for these
incidents (Week 14).

## Running it in the stack

- `create_incident` stores an incident (id = hash of its session ids, so never twice) and enqueues
  `analyse_incident` on its own RQ queue `analysis`, served by `python -m app.workers.main
  --analysis`. LLM jobs take minutes, so they must never block log parsing on the `ingest` queue.
- `analyse_incident` **claims** the row first (`pending → analysing`); a duplicate delivery finds
  nothing to claim and returns `skipped`. A worker that died mid-analysis leaves a stale
  `analysing` row that is reclaimed after 30 minutes.
- A sweeper thread re-enqueues lost jobs (pending > 2 minutes, or stale).
- Every model call is linked to its incident (`llm_calls.incident_id`, migration 0009).

## Ablation switches (used in Week 13)

`Deps(use_rag=False)` gives DETECTIVE no runbooks; `Deps(use_judge=False)` skips VERIFY and passes
every hypothesis on marked "not verified"; `Deps(past=None)` turns off similar past incidents (L4);
`Deps(use_scribe=True)` puts SCRIBE back (default False after the Week 12 gate).

## Tests

`tests/test_orchestrator.py`, O01–O17, with a scripted fake model per role: happy path; JUDGE rejects
once then accepts; JUDGE rejects three times (→ "no verified cause"); SCOUT always invalid; DETECTIVE
timeout; SCRIBE fails the fact check twice (→ deterministic report); Ollama unreachable; DETECTIVE
never valid; no runbook; illegal transition; deadline after SCOUT; retrieval error; JUDGE off; RAG
off; a real Postgres run with the full trace stored once (a second delivery is skipped); and the
real client against a closed port (→ FALLBACK in under 30 s; on Linux CI this takes about a second, but on Windows each refused connection costs about 2 s because the OS retries the connect, and LiteLLM makes three requests per attempt (two model-info look-ups and the chat), so the same test measured 28 s on the idle laptop and over 30 s while a model was busy on the CPU: run it with the machine idle). O01–O17 run with SCRIBE on (the
pipeline they were written for); O18 checks the runtime default (SCRIBE off: no SCRIBE call, report
built by code with every fact copied from the verified hypotheses) and O19 that the worker job
follows `SCRIBE_ENABLED`.
`tests/test_injection_e2e.py` runs the full machine on the 10 injection cases (deterministic part
always; live models with `RUN_LLM_TESTS=1`); E6 checks that the code-built report is unchanged by
any of the 10 injections.
