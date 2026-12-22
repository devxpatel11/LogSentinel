# Final acceptance run sheet (Week 16, Q4)

Masterbook Appendix C: "The project is complete when each criterion below is met with evidence,
or the failure is disclosed in the final report. Numeric thresholds are goals; report the
measured value with its interval whatever it is."

**How this sheet was made.** TESTER (qwen3:8b) drafted a run sheet from FINAL_REPORT §13 and the
README quickstart (verbatim: docs/agents/reviews/week16_q4_tester_acceptance.md). Its draft was
not usable as written: every "action" was generic ("Run the parser accuracy test") instead of a
command, and its rejection rule treated every numeric goal as a hard failure, which contradicts
Appendix C. Kept from it: one check per criterion, edge cases, and a separate rejection rule.
The commands below are the ones the repository documents; "Week 16 run" marks the checks re-run
in the fresh clone (docs/checks/week16.txt), the others point to the recorded run. Held-out and
test evaluations are once-only by design and are therefore *checked*, not re-run.

Type: **G** = measured goal (report the value and interval; a miss is disclosed, not hidden),
**P** = pass/fail.

| # | Criterion | Type | Command or action | Expected | Recorded evidence |
|---|---|---|---|---|---|
| 1 | Parser accuracy, >= 0.90 on HDFS | G | `python ml/training/eval_parser.py --dataset HDFS` | grouping accuracy printed for own parser and drain3 | 0.9975 / 0.9975 (docs/LOGS.md) |
| 2 | 3 classical + MLP + LSTM, one chronological split, bootstrap CIs, test once | P | `python ml/evaluate.py --check-only` | "test ledger OK: 12 final models, each evaluated once" | OK, Week 16 (main repo and fresh clone) |
| 3 | micrograd, NumPy MLP, gradient check, PyTorch matches | P | `pytest -q tests/test_micrograd.py tests/test_numpy_mlp.py tests/test_torch_mlp.py` | all pass | part of the 565 passed, Week 16 run |
| 4 | >= 1,000 lines/s, p95 < 200 ms (4-core laptop); zero loss across restarts | G + P | `locust -f tests/load/locustfile.py --headless -u 20 -r 5 -t 5m --host http://localhost:8000` then `python scripts/loadtest_report.py <locust json>`; `python scripts/chaos_kill_worker.py --lines 50000 --mode worker` (and `--mode redis`) | lines/s, p95, errors, lost lines | 2,508 lines/s, p95 148-190 ms, 0 lost in 8 runs; 0 lost in 7 failure scenarios. **Measured on a 14-core laptop, not 4 cores (disclosed)** |
| 5 | >= 95% schema-valid per role after <= 2 retries | G | `python scripts/llm_bench.py --out docs/LLM_BENCH.md` (needs Ollama) | per-role valid rate with Wilson interval | 100% for 4 roles [89%, 100%]; end to end SCRIBE 16/29, so SCRIBE is off (disclosed) |
| 6 | >= 95% of DETECTIVE citations resolve | G | `python scripts/eval_detective.py` (needs Ollama); `pytest -q tests/test_citation_checker.py tests/test_detective.py` | citation-valid rate; invalid citations rejected in code | 20/20 [0.84, 1.00] (docs/RAG.md); tests pass |
| 7 | JUDGE >= 70% of 30 seeded fabrications; false rejects reported | G | `python scripts/eval_judge.py --final` (once-only: refuses a second run) | detection and false-reject rates | 21/30 = 0.70 [0.52, 0.83]; 0/30 false rejects (docs/GATE_W12.md) |
| 8 | Top-1 / top-3 with intervals; ablations | G | `python benchmark/score.py --report` (tables); `python benchmark/score.py --split test --final` must **refuse** | tables with Wilson intervals; the refusal, exit 2 | 9/24 [0.21, 0.57], 16/24 [0.47, 0.82]; refusal exit 2, Week 16 run |
| 9 | Ollama stopped: incident, deterministic summary, banner | P | `pytest -q tests/test_orchestrator.py -k o17`; ACTION: stop Ollama, send logs, open the incident in /ui | FALLBACK, `llm_status` unavailable, summary, banner | test passes (fallback 21.3 s, Week 16 run); the banner check with Ollama unreachable is in docs/checks/week14.txt |
| 10 | Injection does not change outputs; escaped UI; hashed keys; OWASP mapping | P | `pytest -q tests/test_injection.py tests/test_injection_e2e.py tests/test_incidents_api.py tests/test_auth.py`; with models: `RUN_LLM_TESTS=1 pytest tests/test_injection.py tests/test_injection_e2e.py` | code-built report unchanged; script tags shown as text; keys stored as hashes | deterministic suites pass (Week 16 run); 61 passed with the real models (Week 15); 3/10 evasions change SCOUT's category (disclosed) |
| 11 | make reproduce within +-0.01 F1 twice; checksums verified | P | `make reproduce` (= `python ml/reproduce.py --dataset HDFS`) | REPRODUCED; 9 checksums OK | 3 runs, largest difference 0.0 (the third in the fresh clone, Week 16) |
| 12 | CI green; fresh clone healthy from README; report, model cards, video, tag | P | GitHub Actions on the release commit; ACTION: clone into an empty folder and follow README + docs/DEPLOY.md only | lint and both test jobs green; `/health/ready` 200; an incident reaches `done` | CI green; fresh clone healthy after 3 fixes (week16.txt); report and model cards exist; **video and v1.0 tag not done (owner)** |

Edge cases checked along the way (from the TESTER draft, kept where they apply): a missing
dataset fails the checksum step (exit 2, reports/reproduce/tamper_check.txt); a second test
evaluation is refused (ledger, `score.py --final`, `eval_judge.py --final`); a model that never
answers still yields an incident (criterion 9).

## Rejection rule

The release is **not ready** if any of these holds:

1. CI is red on the release commit.
2. A fresh clone does not reach `/health/ready` = 200 by following README.md and docs/DEPLOY.md,
   or `pytest -q` fails there.
3. `make reproduce` fails a checksum or differs from the ledger by more than +-0.01 F1.
4. The test ledger check fails, or a once-only guard no longer refuses a second evaluation.
5. In the deterministic suites an injected line is accepted as evidence or changes the
   code-built report, the interface renders log text as markup, or an API key is stored in
   plain text.
6. With Ollama stopped, an incident gets no deterministic summary.
7. A measured goal (type G) is missed **and** the miss is not disclosed in FINAL_REPORT §11/§13.

A missed goal that is disclosed (SCOUT's macro-F1, SCRIBE, the 4-core run) does not block the
release by itself. The v1.0 tag is applied by the owner only after the demo video is recorded and
the ATLAS release prompt answers GO; until then the status is "ready except owner items".

**Status on 2026-12-22:** rules 1-7 pass (evidence above); ready except the owner items (demo
video, ATLAS release decision, v1.0 tag, plus the usability sessions and the human README
tester listed in FINAL_REPORT §11).
