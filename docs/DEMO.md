# Demo script and hard questions (Week 16, Q3)

A 6-7 minute recorded demo, following the masterbook's timing. The video itself is the owner's to
record (any free screen recorder; rehearse twice; stay under 7 minutes). Every number spoken below
is in docs/FINAL_REPORT.md.

## Before recording

- Stack up (`docker compose -f docker-compose.prod.yml --profile prod up -d`, docs/DEPLOY.md), API key
  at hand, browser on http://127.0.0.1:8000/ui logged in, a terminal in the repository.
- The live part takes several minutes on CPU, so **start the fault about 10 minutes before
  recording** (or use one incident already analysed and show its page; say which you did).
  Demo stack and an injected fault: `demo/` (docs/BENCHMARK.md §1-2), for example the `db_down`
  fault, or replay a stored test incident with `scripts/load_demo_incidents.py` (no model calls).
- Close other applications: the 8B model needs about 7 GB of RAM.

## Script

| Time | Show | Say (in your own words) |
|---|---|---|
| 0:00-0:30 | README top | Small teams cannot read all their logs and hear about outages late. Rules catch only the failures someone foresaw; an LLM asked to "summarise the logs" invents plausible causes. LogSentinel learns what normal looks like, groups the unusual into incidents, and asks local models for causes that must cite real log lines, then checks them. Nothing leaves the machine. |
| 0:30-2:00 | README architecture diagram | One line through the pipeline: ingest API (keys, validation, redaction, idempotency) → queue → parser and session builder → anomaly model (logistic regression decides; LSTM score kept as evidence) → incident with at most 40 evidence lines → SCOUT triage → runbook search → DETECTIVE hypotheses citing line ids → JUDGE checks each against only those lines → report built by code. Stress the rule: code does everything that can be computed; models only triage, hypothesise and verify; every reply schema-checked; no model can act. |
| 2:00-4:00 | the web interface: overview → incident list → detail page (the public home page at `/ui` explains the same pipeline in plain words) | The injected fault (say which, for example the database stopped): the incident, its category and severity, the evidence lines, each hypothesis with its cited lines and JUDGE's verdict (supported / partial / unsupported), and the report. Each hypothesis shows its cited lines inline (`[id]` and the text); find one of them in the numbered evidence list below to show it is a real log line. Show the feedback buttons. If you have it, show a `fallback` incident (Ollama unreachable): there is still a deterministic summary and a banner. |
| 4:00-5:30 | FINAL_REPORT.md tables | Results with intervals: HDFS detection F1 0.995 [0.993, 0.997] but 0.88 on new patterns; root cause first 9/24 = 0.38 [0.21, 0.57], in the top three 16/24 = 0.67 [0.47, 0.82]; retrieval and JUDGE gave no measurable improvement; JUDGE catches 21/30 seeded fabrications; ingest 2,508 lines/s with p95 under 190 ms and no data lost in any failure test. |
| 5:30-6:30 | FINAL_REPORT.md §11 | Limits, stated plainly: research data, one demo app and 24 test incidents, CPU-only minutes per incident, SCRIBE failed its gate and was replaced by code, JUDGE checks support not causation. Lessons: validity is cheap to enforce in code, correctness must be measured; measure before optimising (the load-test fix came from profiling, not guessing). |

## Five hard questions, with the answer and its evidence

1. **Why not just write rules?** Rules need someone to foresee the failure. The learned model
   flagged sessions whose template counts look like past anomalies (HDFS F1 0.995), and the window
   detector caught all 40 injected faults with 0 of 464 healthy windows flagged, without a rule
   per fault. But on genuinely new HDFS patterns F1 drops to 0.88 [0.79, 0.96] (n = 115), so the honest answer
   is "rules and models complement each other; the model saves writing rules for known patterns".
   (docs/BASELINES.md, docs/BENCHMARK.md §4)

2. **Why local models instead of a hosted API?** Logs contain personal data and secrets; with
   local models nothing leaves the machine and nothing costs per call (a project constraint: no
   paid API). The price is speed (minutes per incident on CPU) and model size (3-8B, so weaker
   reasoning). (docs/MODELS.md, docs/PERFORMANCE.md)

3. **How do you know the verifier works?** It was measured, not assumed: on 30 seeded
   fabrications plus 30 true claims JUDGE flagged 21/30 = 0.70 [0.52, 0.83] and wrongly rejected
   0/30. It is weak on changed numbers (2/6) and, in the benchmark, removing it changed nothing:
   it checks whether the lines support a claim, not whether the claim is the cause. So it is a
   safeguard against invented evidence, not a correctness guarantee. (docs/GATE_W12.md,
   docs/ERROR_ANALYSIS.md)

4. **Can a log line hijack the models?** Log text is treated as attacker-controlled: it is
   neutralised, framed as data, lines that read like orders are withheld, every reply is
   schema-checked, and the report is built by code. On 10 hand-written injection logs the report
   never changed (61 LLM-backed tests pass), but 3 of 10 harder evasions (another language, forged
   log lines) still change SCOUT's category, so its output is never acted on automatically.
   (docs/SECURITY.md)

5. **Is 0.38 top-1 good enough to use?** Not as an oracle. It means the first suggestion is right
   in about 4 of 10 held-out incidents and the right cause is among three in about 7 of 10, with
   wide intervals on 24 incidents from one application. It is a triage aid that points an engineer
   at cited evidence; the error analysis shows where it fails (mostly retrieval) and which fixes to
   test next. (docs/BENCHMARK.md §5, docs/ERROR_ANALYSIS.md)

Further questions worth rehearsing: why logistic regression is served instead of the neural
networks (simpler, same 14 misses as the MLP; fusion with the LSTM was worse); why SCRIBE was
dropped (16/29 below a 90% line written before the test); what you would change first (evaluate
the two error-analysis fixes on new incidents; an end-of-session token for the LSTM).
