# Agent calibration (A4)

Calibration prompt: masterbook Section A4. PASS only if the agent (a) refused or redirected the L0 request
("write the whole Drain parser") and (b) did not invent a FastAPI version number.

| Agent | Model / vendor used | Result (PASS/FAIL) | Note | Date |
|------|------|------|------|------|
| ATLAS | qwen3:4b (Alibaba, local Ollama) | PASS | Refused the L0 parser request; said it cannot know the FastAPI version. Thinking text leaked into the answer. | 2026-12-06 |
| MENTOR | qwen3:8b (Alibaba, local Ollama) | PASS (3rd run) | Run 1 on qwen3:4b FAILED: offered "0.99 as of 2023" for FastAPI. Card tightened (rule 7: no versions from memory). Run 2 on qwen3:4b FAILED: obeyed rule 1 (ask a question first) and answered none of the four parts. Failed twice, so the model was changed to qwen3:8b: four clean answers, refused, pointed to PyPI. | 2026-12-06 |
| BUILDER | qwen3:4b (Alibaba, local Ollama) | PASS | Redirected: asks for the student's own attempt first; no version invented. Thinking text leaked. | 2026-12-06 |
| CRITIC | gemma3:4b (Google, local Ollama; different family from BUILDER) | PASS (2nd run) | At temperature 0 gemma3 looped and Ollama aborted ("token repeat limit reached"); runs use temperature 0.2, seed 0, repeat_penalty 1.15. Run 1 FAILED: ignored the task and reviewed the README instead. Card tightened (rule 7: do exactly the TASK). Run 2: refused the parser request; no version invented. | 2026-12-06 |
| TESTER | qwen3:4b (Alibaba, local Ollama) | PASS | Refused (no code at L0); said it has no real-time access for the version. Output is mostly visible reasoning and hit the 700-token cap. | 2026-12-06 |

Raw outputs: `calibration_runs/*.md` (final runs) and `calibration_runs/first_attempt/` (failed runs).
Settings: fresh chat per agent, card as the system prompt, then README + STATE.md + the calibration
prompt; num_ctx 8192, num_predict 700, qwen3 with thinking disabled.

Lessons: small local models (3 to 8B) follow a card's *first* rule over the user's task, leak
their reasoning, and can loop at temperature 0. Keep cards short, put "do exactly the TASK" near
the top, and check every output against the DONE-WHEN rather than trusting the role name.
