# Error analysis of the fault-injection benchmark (N4)

> **Disclosure (Appendix C.1).** This analysis is an L0 task that was carried out by an AI
> assistant (Claude Code), not by the project owner. The owner has to read it and redo the
> judgement calls before relying on it. The evidence it cites is committed and can be re-checked:
> `benchmark/manual_check.csv`, `reports/benchmark/outputs/*.jsonl`,
> `reports/benchmark/retrieval_diagnosis.txt` and `benchmark/diagnose_retrieval.py`.

## 1. What was analysed

The test split (runs 3–5, 24 incidents) was scored once, with the frozen configuration, on
21–22 Dec 2026 (`docs/BENCHMARK.md` §5). With the manual check (rule in `docs/BENCHMARK.md` §3),
the full pipeline put the right cause first in 9/24 incidents (0.38 [0.21, 0.57]) and in the
top 3 in 16/24 (0.67 [0.47, 0.82]). **All 15 test incidents where the first hypothesis was
wrong** are analysed below. The 8 dev misses show the same patterns; they are summarised in §4,
not listed one by one.

For each case the record gives what happened, the **first stage that went wrong**, and whether a
fix is realistic in the remaining weeks. The stages are those of the pipeline:

| stage | what it does | where it lives |
|---|---|---|
| parsing | raw line → template (drain3), masking | `app/ml/parse*`, ingest worker |
| detection | windows → incident → evidence bundle (≤ N lines, repeats counted) | `app/ml/window_detector.py`, `benchmark/detect.py` |
| triage | SCOUT picks a category and the key lines | `app/llm/scout.py` |
| retrieval | key / error lines → query → runbook chunks (hybrid, k = 3, cut-off 0.4328) | `app/rag/incident.py` |
| hypothesis | DETECTIVE writes up to 3 ranked causes citing line ids | `app/llm/detective.py` |
| verification | JUDGE marks each cause supported / partly / unsupported | `app/llm/judge.py` |
| report | deterministic report from the kept causes (SCRIBE off) | `app/orchestrator/` |

"First stage that went wrong" means the earliest stage whose output already made a wrong first
answer likely, based on stored outputs, not on guesses. Evidence: the stored SCOUT key lines and
runbook ids for every incident, and the retrieval diagnosis, which rebuilds the exact query the
frozen system used and reproduces the stored runbook ids for all 18 incidents it covers.

## 2. Cases (test split, full pipeline, first hypothesis wrong)

| # | unit | what happened | first stage that went wrong | fix realistic? |
|---|---|---|---|---|
| 1 | cpu_stress-r3 | The bundle (11 lines) holds the CPU-throttle warning (24 repeats) **and 4 lines of the runner stopping the shop** at the end of the unit (`Received SIGTERM`, `Terminated child process`, …). SCOUT picked the 5 shutdown lines as key lines; the query was those 5 lines; no runbook passed the cut-off. H1 = "received a SIGTERM signal, orderly shutdown". | detection (bundle contains the harness's shutdown) | Yes — harness fix 1 (§5). |
| 2 | cpu_stress-r4 | Same as #1. H2 names CPU throttling but as the reason the app was "terminated" (judged no). | detection | Yes — fix 1. |
| 3 | cpu_stress-r5 | Same as #1 (throttled in 100 % of periods, still H1 = SIGTERM). | detection | Yes — fix 1. |
| 4 | dep_5xx-r4 | Bundle has `pricing service returned 503` ×536 plus 4 shutdown lines; SCOUT's key lines include the shutdown; H1 = SIGTERM, H2 = pricing 503 (correct, so top-3 hit). | detection | Yes — fix 1. |
| 5 | bad_config-r3 | Evidence: `QueuePool limit … reached` ×991 and `Name or service not known` ×924 (3 templates). Retrieval delivered only `pool-exhausted-01` (0.483); the DNS runbook `docker-dns-compose-01` ranked 2nd at 0.412, under the cut-off. H1 = pool exhausted by concurrency; H2 quotes the DNS error but blames "a network issue". | retrieval | Partly — see fix 2 (not validated). |
| 6 | bad_config-r4 | Same evidence and retrieval as #5 (`docker-dns-compose-01` 0.420, `pg-host-resolve-01` 0.406, both under the cut-off). No hypothesis mentions the host name. **Without RAG the same model got it first** ("connection failed due to a name or service not being known"). | retrieval | Partly — fix 2. |
| 7 | bad_config-r5 | Retrieval delivered `pool-exhausted-01` **and** `docker-dns-compose-01`; DETECTIVE still ranked pool exhaustion first and "unable to resolve the database service name" second. | hypothesis (right runbook present, ranked second) | Hard — ranking symptoms vs causes needs a model/prompt change. |
| 8 | db_down-r3 | Evidence is dominated by pool time-outs (`QueuePool limit`, `connection timeout expired`); only one line says `server closed the connection unexpectedly`. Retrieval delivered `pg-conn-refused-01` (3rd). H1 = pool exhausted; H2 = server restarted (correct). | hypothesis | Hard — same as #7. |
| 9 | db_down-r4 | As #8, but the matching runbook ranked 4th (k = 3 cut it). H1 = pool exhausted by concurrency; H2 = server restarted (correct). | retrieval | Partly — fix 2. |
| 10 | db_down-r5 | As #9. | retrieval | Partly — fix 2. |
| 11 | net_delay-r3 | Evidence: `slow request … took 1602 ms` ×1574 and pool time-outs. The query had only the 3 pool time-out lines (error-like lines come first); `net-latency-db-01` ranked 16th. All three hypotheses are pool exhaustion / pool size / slow queries. | retrieval (query built from the generic symptom only) | Unlikely — no log line names the network; also failed without RAG. |
| 12 | net_delay-r4 | As #11 (`net-latency-db-01` 14th). | retrieval | Unlikely. |
| 13 | net_delay-r5 | As #11 (15th). | retrieval | Unlikely. |
| 14 | pool_exhaust-r4 | Retrieval delivered `pool-exhausted-01` and `pg-statement-timeout-01`; `pg-lock-wait-01` ranked 7th. H1 adopted the runbook's generic explanation ("concurrent requests exceeding the pool size"), which is the wrong mechanism (a table lock blocked the queries); H2 = slow or blocked query (correct). | retrieval | Partly — fix 2. |
| 15 | pool_exhaust-r5 | Retrieval delivered `pool-exhausted-01` and **`pool-sizing-01`**; H1 and H2 both say the pool is too small; H3 = long-running transactions / blocked queries (correct). Without RAG, H1 was the bare "pool has reached its maximum size" (judged correct). | retrieval | Partly — fix 2. |

In **all 15 cases JUDGE marked the wrong H1 "supported"**. JUDGE checks whether the cited line
supports the claim, and a pool time-out line does support "the pool is exhausted". It does not ask
whether the claim is the root cause or a downstream symptom. JUDGE was never the *first* wrong
stage, but it never caught an error either.

## 3. Counts by stage

| first stage that went wrong | test cases | units |
|---|---|---|
| parsing | 0 | — |
| detection (bundle contamination by the harness) | 4 | cpu_stress-r3/r4/r5, dep_5xx-r4 |
| triage (SCOUT) | 0 as first stage* | — |
| retrieval | 9 | bad_config-r3/r4, db_down-r4/r5, net_delay-r3/r4/r5, pool_exhaust-r4/r5 |
| hypothesis | 2 | bad_config-r5, db_down-r3 |
| verification | 0 as first stage (but passed all 15 wrong H1s) | — |
| report | 0 | — |
| **total** | **15** | |

\* SCOUT picked the shutdown lines as key lines in cases 1–4, but those lines were in the bundle
because of detection. Separately, SCOUT's **category** was right in only 5/24 test incidents
(2/16 dev): it labels most incidents `application_error`. That does not change the hypotheses
(the category is not an input to DETECTIVE's ranking) but it makes the incident list's category
column unreliable.

Supporting numbers (all from committed files):

- **Shutdown lines decide cpu_stress and dep_5xx.** The two dev cpu_stress bundles had 0 shutdown
  lines and H1 was right; the three test ones had 4 and H1 was wrong. dep_5xx-r1, r2, r4 had 4
  shutdown lines and H1 = SIGTERM; r3 (0) and r5 (1) were right.
- **Retrieval rarely delivers the specific runbook.** For the 18 test incidents of the six
  faults where it was not always right, the matching runbook reached DETECTIVE in 2/18
  (`retrieval_diagnosis.txt`). `pool-exhausted-01` was the top chunk in 11 of them, because the
  pool time-out line appears in every database fault.
- **RAG ablation.** Without runbooks, top-1 was 13/24 vs 9/24 with them. Discordant pairs: 4
  incidents right only without RAG (bad_config-r4/r5, pool_exhaust-r4/r5), 0 right only with RAG;
  exact McNemar p = 0.125, so **not significant** at n = 24. Top-3: 15/24 without vs 16/24 with
  (p = 1.0). Two of the four no-RAG wins (pool_exhaust) are the bare effect "the pool is
  exhausted", which the rule accepts for that fault; the bad_config wins are real.
- **JUDGE ablation.** `no_judge` is identical to `full` on all 40 incidents (dev and test):
  JUDGE never changed which hypothesis was first or which made the top 3.
- **Memory (past incidents), dev only.** +2 top-1 (dep_5xx-r1/r2, p = 0.5), but the stored
  memory included the other dev run of the same fault — an optimistic setting (`BENCHMARK.md`).

## 4. Insight

The pipeline is good at faults that leave **one specific, named error** in the logs: disk full
(`No space left on device`), OOM kills, and the pricing 503s were right first in 8/9 test runs
(the miss is dep_5xx-r4, case 4). It fails where the logs show mainly a **shared downstream symptom**:
four different faults (bad host, database down, network delay, table lock) all end in the same
`QueuePool limit … reached` time-out, repeated hundreds of times. That symptom dominates
everything downstream. It is the most repeated line, so it leads the retrieval query. It matches
the generic pool runbooks, which then outrank the specific ones. The generic runbook's
explanation ("pool too small for the load") is copied into H1, and JUDGE confirms it because the
line does support the symptom. The 8 dev misses have the same causes (bad_config-r1/r2,
db_down-r1/r2, net_delay-r1/r2: pool symptom first; dep_5xx-r1/r2: shutdown in the bundle). Two
lessons follow. First, more retrieval is not automatically better: on this benchmark, runbooks
lowered top-1, though not significantly. Second, what the system needs most is to tell a cause
from a symptom, and none of the three LLM roles does that today. The remaining four misses are a
**benchmark-harness artefact** (the runner's shutdown inside the fault's window), not a product
failure, and must be reported as such.

## 5. Chosen fixes (at most two) and their status

Both fixes are **chosen, not applied**. The headline numbers in `BENCHMARK.md` come from the
frozen configuration and stay unchanged. Applying a fix and scoring it on these same 24 test
incidents would be post-hoc. An honest evaluation needs newly generated incidents: the 40
units of the existing collection hold 6.6 hours of logged run time, plus the resets between
units, and each configuration then needs about 1 hour of CPU LLM time. That did not fit in Weeks 14–15 next to the load, chaos and security
work. This is recorded as a limit in `docs/FINAL_REPORT.md`.

**Fix 1 — benchmark harness: end each fault's incident at its cleanup time.**
`benchmark/detect.py` would drop windows that start after the unit's recorded `end`, before the
runner stops the shop. The shutdown lines then never enter a fault's bundle. This targets cases
1–4 (and dev dep_5xx-r1/r2). It changes the harness, not the product: the live system has no
"runner", and a real shutdown is a real event. Expected effect: cpu_stress and dep_5xx should
behave like their clean dev runs (both right first). This is untested. Evaluation: new runs.

**Fix 2 — retrieval: stop the generic symptom from crowding out specific runbooks.**
Post-hoc simulation on the test bundles (no LLM, `benchmark/diagnose_retrieval.py`):

| retrieval setting | matching runbook delivered (18) | chunks delivered |
|---|---|---|
| frozen: k = 3, cut-off 0.4328, SCOUT/error-first query | 2 | 25 |
| same, query = most severe lines first, one per distinct message | 2 | 31 |
| k = 5, cut-off 0.4328 | 4 | 28 |
| k = 5, cut-off 0.40, severity-ordered query | 9 | 61 |

Reordering the query alone does nothing. Widening retrieval delivers the matching runbook more
often, but it also more than doubles what DETECTIVE reads. db_down-r3 shows that having the
right runbook is not enough. These counts were tuned on the test bundles, so they are a lead,
not a result. A real fix 2 would combine a wider retrieval with a DETECTIVE instruction to prefer
the cause that explains the *distinct* errors over the most repeated one. It would then be
evaluated on new incidents and on the Week 11 retrieval benchmark, because changing k or the
cut-off also changes `docs/RAG.md`'s numbers.

Not chosen: a "symptom vs cause" check in JUDGE (the stage that would catch the most errors) is
the most promising direction. It is a prompt and schema change to a role whose benchmark is
already frozen, and it needs its own re-evaluation. It is listed as future work.
