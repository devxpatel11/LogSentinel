# RAG — runbooks, retrieval and DETECTIVE (Week 11, L0–L4)

DETECTIVE proposes root causes, and each one must cite log lines. Retrieval gives it a few short runbook chunks written for the demo stack, so a hypothesis can say "this matches runbook X". This page records:

- what the knowledge base contains;
- how retrieval was chosen and how well it works;
- how DETECTIVE behaves on real dev bundles;
- what is still open.

## 1. Corpus (L0)

`runbooks/*.md` holds **42 chunks**, each written in our own words from official documentation:

- **34 fault chunks** for the components of the Week 13 demo stack: FastAPI/uvicorn, PostgreSQL, SQLAlchemy pool, Redis, Docker, Linux OOM and disk-full, config, outbound HTTP dependency, plus HDFS and the JVM.
- **8 distractors**: RabbitMQ, nginx, TLS, logrotate, clock skew, Java GC and others. No Week 13 fault maps to them; they exist to test that retrieval does not "find" something for everything.

**Format**

- Front matter: `id`, `component`, `kind` (fault/distractor), `title`, `source_url`.
- Four sections: Symptoms (log patterns), Probable causes (most likely first), Checks, Safe remediation.
- Each chunk is 80–158 words and covers one idea.

**Tests** (`tests/test_retrieval_metrics.py`) check:

- corpus size;
- at least 8 distractors;
- every chunk has a source;
- every chunk is 80–200 words;
- all four sections are present;
- a **destructive-wording guard**: remediation may not contain `rm -rf`, `DROP`, `TRUNCATE`, `--force` or similar unless it is behind "only after confirming…". This test caught two chunks during writing, and both were reworded.

**Sources.** Every `source_url` was fetched on 2026-12-14 and all 42 returned HTTP 200. The domains are postgresql.org (10), docs.docker.com (7), man7.org (5), docs.sqlalchemy.org (3), redis.io, fastapi, hadoop.apache.org, 12factor.net and others.

The masterbook also asks the owner to *open* each source and read it. That reading step is an owner check, listed in docs/STATE.md.

**Rebuilding the corpus.** The chunks are re-ingested by `scripts/ingest_runbooks.py`. It:

- embeds only chunks whose sha256 changed;
- upserts them into `runbook_chunks`;
- deletes removed chunks;
- exports `reports/rag/runbook_index.json` (the same vectors, so benchmarks can run with Docker stopped);
- runs 3 sanity queries.

**CRITIC accuracy review — triage.** Reviews (qwen3:8b, verbatim, run after the held-out
evaluation): `docs/agents/reviews/week11_l0_critic_runbooks_part1.md` (21 chunks) and `_part2.md`
(21 chunks). Both: APPROVE WITH CHANGES. Each finding was checked against the chunk and its source:

| Chunk | CRITIC | Decision | Reason |
|---|---|---|---|
| app-worker-died-01 | Major: "restarts keep the service up but do not remove the cause" is unsafe | **Rejected** | The sentence already says what the suggested fix asks for (restarts are not the fix). |
| app-slow-all-endpoints-01 | Major: remediation is vague | **Rejected, noted** | The Checks section names the steps (compare request time with DB/cache time, event-loop lag, CPU of the container and its processes); remediation is meant to stay short. |
| docker-cpu-limit-01 | Major: "adding replicas on an already saturated host does not help" is wrong | **Rejected** | On the *same* saturated host, more replicas share the same CPUs; replicas help only on other hosts. The statement is correct as written. |
| docker-disk-usage-01 | Major: volume removal is dangerous | **Rejected** | The chunk already says to remove a volume only when its contents are known to be disposable. |
| docker-oom-killed-01 | Major: disabling the OOM killer | **Rejected** | The chunk says disabling it is unsafe, which is what CRITIC recommends. |
| docker-restart-policy-01 | Major: implies restart policies are not useful | **Rejected** | The sentence says "use it for resilience, not as the fix". |
| pg-conn-refused-01 | Major: "do not delete the data directory" | **Rejected** | Already the safe instruction (find the reason in the log first). |
| pg-wal-disk-panic-01 | Major: allow removing WAL files in some cases | **Rejected (unsafe suggestion)** | PostgreSQL docs warn never to delete WAL files by hand; the chunk follows them. |
| pool-exhausted-01 | Major: "only moves the queue into the database" is incorrect | **Rejected, noted** | With slow or blocked queries, a larger pool lets more of them wait inside PostgreSQL (locks, CPU) instead of in the pool; the wait moves, it does not disappear. Wording kept. |
| tls-cert-expired-01 | Minor: alert advice not actionable | **Rejected** | Distractor chunk; no Week 13 fault depends on it. |

No chunk was changed. 6 of 10 "Major" findings asked for wording the chunk already had: this local
model flags negative safety sentences ("do not …") as unsafe. The corpus also stays frozen because
the held-out retrieval numbers in §3 were measured on exactly these vectors.

## 2. Embeddings in pgvector (L1)

**Model.** `nomic-embed-text` via Ollama: 768 dimensions, with the task prefixes `search_document: ` and `search_query: `. Vectors are L2-normalised (`app/rag/embed.py`).

**Storage.**

- Table `runbook_chunks`, with `embedding vector(768)` (migration 0007).
- HNSW index with `vector_cosine_ops`.
- Search uses `cosine_distance` ordering (`app/rag/store.py`).
- `GET /v1/runbooks/search?q=…&k=…` (API key, rate-limited) returns id, title, component, source URL, distance and similarity. It returns `503 embeddings_unavailable` when Ollama is down.

**Checks** on all 50 queries (`reports/rag/dev.json` → `pgvector_checks`):

| check | result |
|---|---|
| exported index ranks identically to pgvector exact search (top 5) | 50/50 |
| HNSW top-5 overlap with exact search | 1.00 |
| median query time, exact vs HNSW | 3.93 ms vs 3.85 ms |

With only 42 rows, HNSW gains nothing yet. It is there for when incident memory grows.

## 3. Retrieval evaluation (L2)

**Queries.** `benchmark/retrieval/queries.csv` has **50 queries**:

- 40 have known relevant chunk ids;
- 10 have no answer;
- they are split alternately into **25 dev / 25 held-out**, fixed before any run.

**Metrics** (`app/rag/metrics.py`; toy-example tests in `tests/test_retrieval_metrics.py`):

- **recall@5** and **MRR**, computed over answerable queries;
- **cut-off accuracy**: an answerable query counts as correct if a relevant chunk is in the top 3 at or above the cut-off; a no-answer query counts as correct if its best score is below the cut-off.

**Methods**

- **TF-IDF**: scikit-learn, sublinear tf.
- **Embedding**: cosine similarity.
- **Hybrid**: 0.5·embedding + 0.5·TF-IDF. α = 0.5 was fixed *before* evaluation; there was no tuning.

**Choosing the cut-off.** On dev only, the cut-off is the value that maximises cut-off accuracy. When several values tie, it is the midpoint of the best range.

**Choosing the method.** Also on dev only. The rule was fixed in advance: recall@5, then MRR, then cut-off accuracy.

**Dev results** (`reports/rag/dev.md`, 25 queries: 20 answerable, 5 no-answer):

| Method | recall@5 | MRR | cut-off | cut-off accuracy |
|---|---|---|---|---|
| TF-IDF | 0.933 | 0.914 | 0.2084 | 0.760 |
| embedding | 0.983 | 0.967 | 0.6314 | **1.000** |
| **hybrid** | **1.000** | 0.942 | 0.4328 | 0.920 |

**Held-out results** (`reports/rag/heldout_final.md`, evaluated **once**; a second run is refused):

| Method | recall@5 | MRR | cut-off accuracy |
|---|---|---|---|
| TF-IDF | 0.917 | 0.975 | 0.960 |
| embedding | 0.892 | 0.925 | 0.920 |
| **hybrid (used)** | **0.942** | **1.000** | **0.960** |

**Outcome**

- The goal of recall@5 ≥ 0.8 for the best method is met on held-out: hybrid scores 0.942.
- `configs/retrieval.yaml` sets the production values: hybrid, cut-off 0.4328, k = 3, query built from up to 5 key or error-like lines.

**Disclosure about the method choice.**

- Hybrid was chosen by the predeclared rule (best dev recall@5), even though embedding-only had better dev cut-off accuracy (1.00 vs 0.92).
- With 25 dev queries, those differences are one or two queries, so they are within the noise.
- On held-out, the three methods are also within one to three queries of each other.
- We claim only that all three retrieve well on this small corpus and that hybrid met the goal.
- We do **not** claim that hybrid is better than the others in general.

**Held-out miss.** Hybrid misses only one held-out query: q10, "insert into orders failed with DiskFull while reads still work".

- The right chunk, `pg-disk-full-01`, is ranked first, but its score of 0.375 is below the cut-off.
- In production, DETECTIVE would therefore be told "no relevant runbook found" for that query.

This is the cost of a cut-off chosen to reject no-answer queries: all 5 held-out no-answer queries were correctly rejected.

## 4. DETECTIVE (L3)

**What it does** (`app/llm/detective.py`, prompt `app/llm/prompts/detective.md` + `detective_user.txt`, masterbook text):

- DETECTIVE (`qwen3:8b`, thinking off, temperature 0.2, seed 0) receives:
  - the evidence bundle;
  - SCOUT's category and key lines;
  - up to 3 runbook chunks above the cut-off, or the sentence "no relevant runbook found".
- It returns 1–3 hypotheses. Each one has a cause, 1–5 cited line ids, the ids of any runbooks it used, and a confidence.

**Citation checker** (`app/llm/citations.py`). This is deterministic code, with no model involved. A hypothesis fails if:

- it cites no line;
- it cites a line that is not in the bundle;
- it cites a line that was *withheld* by the injection guard. This rule was added in Week 12, after the end-to-end injection test showed that such a line could otherwise be "cited";
- it names a runbook that was not provided;
- it duplicates an earlier hypothesis.

On failure, DETECTIVE is asked again with the problems listed, at most 2 times. Tests: `tests/test_citation_checker.py` (the masterbook cases plus near-duplicates) and `tests/test_detective.py` (D01–D12).

**Reliability on dev bundles** (`scripts/eval_detective.py`, live, Docker stopped; `reports/detective/`):

| run | bundles | schema-valid after ≤2 retries | citation-valid after ≤2 retries | valid on 1st attempt | median DETECTIVE time |
|---|---|---|---|---|---|
| first 20 dev bundles (all BGL) | 20 | 20/20 [0.84, 1.00] | 20/20 [0.84, 1.00] | 20/20 | 48.7 s |
| supplement: first 5 HDFS dev bundles | 5 | 5/5 [0.57, 1.00] | 5/5 [0.57, 1.00] | 5/5 | 89.4 s |

Brackets are 95% Wilson intervals. The target of ≥ 95% schema-valid and citation-valid after at most 2 retries is met. With n = 20, though, the interval only shows that the true rate is above about 84%.

**Disclosure.** Only 1 of the 25 bundles had a runbook chunk above the cut-off (HDFS `hdfs-block-replication-01`, score 0.434), and DETECTIVE did not cite it. The runbooks were written for the Week 13 demo stack, not for BGL supercomputer logs, so "no relevant runbook" is the *correct* retrieval result for BGL.

The consequence is that these runs test DETECTIVE's format and citations, **not** whether runbooks help. That question is answered by the Week 13 ablation (no-RAG vs full) on the demo-stack incidents.

**Hallucination patterns.** These were found by reading all 25 outputs and by the CRITIC hunt in `docs/agents/reviews/week11_l3_critic_hallucination.md`. All are valid *citations*; the problem is whether the cited lines support the claim.

1. **The symptom restated as the cause.** "A network connection failure occurred due to the application being unable to read the message prefix". The cited line shows the symptom only.
2. **Speculation beyond the lines.** Register dumps ("1eeeeeee", "ffffffff") are read as "memory corruption". A routine "Receiving block" line becomes "network congestion or misconfiguration". A missing BlockInfo becomes a "disk error".
3. **Padding citations.** Machine-check hypotheses cite the interrupt line plus four register-dump lines that say nothing about the claim.
4. **Near-duplicate hypotheses.** The checker catches only exact or ≥ 0.9-similar text on the same lines. Semantically equal claims worded differently pass, as in inc-039506473de4: three "hardware/memory" variants citing the same lines.
5. **Literal reading of an error.** "Cannot allocate memory" from `ciod` while creating a node map is read as a memory shortage, although the labelled cause is the node-map configuration.

Patterns 2 and 3 are what JUDGE must catch. The JUDGE benchmark (`benchmark/judge`, Week 12) seeds exactly these: `irrelevant_line` (padding), `overstated` and `swapped_cause` (speculation). Pattern 4 stays a known limit of the deterministic checker.

**CRITIC hallucination hunt — triage.** CRITIC (qwen3:8b, 10 incidents, 23 hypotheses; verdict
APPROVE WITH CHANGES) marked 21 hypotheses "not supported" and 2 "partly", nearly all with the same
reason ("the cause is inferred without direct evidence"). Decision: **accepted in direction, not
in count.** The finding matches patterns 1-3 above; the per-row count is not used as a measurement,
because the reason is identical for almost every row and some rows judge lines that are only
context (e.g. the HDFS "block added / deleted / served" rows describe what the hypothesis is about,
not a claim that those lines prove a fault). The fix CRITIC asks for, "flag a hypothesis as
unsupported when the cited lines do not support it", is exactly JUDGE's job (Week 12, M0): one
call per hypothesis, seeing only the cited lines, with a measured detection rate on a seeded
benchmark. DETECTIVE's prompt is not changed now, so the reliability numbers above stay valid.

## 5. Similar past incidents (L4, optional)

`app/rag/memory.py` and migration 0008 (`incident_memory`, with a partial index on rows that have a `confirmed_cause`):

- Only incidents whose cause a person confirmed are retrievable.
- At most **2** past incidents are returned. Similarity must be at least the dev embedding cut-off of **0.6314**.
- Each one is cut to 300 characters, neutralised like log text, and placed in a section labelled `<<<PAST … PAST>>>` saying "for reference, may not apply".
- The citation checker still requires every hypothesis to cite lines of the *current* bundle.
- `Deps.past = None` switches the feature off; this is the ablation flag.
- Tests are in `tests/test_memory.py`.

**Measurement.** The masterbook keeps L4 only if it measurably helps on dev bundles. This needs incidents with *confirmed* causes, and the public BGL/HDFS bundles have only category labels.

The ablation therefore runs on the Week 13 **dev** fault-injection incidents. There, the injected fault is the confirmed cause, and the result is recorded in docs/ERROR_ANALYSIS.md. Until then the feature is off by default in the pipeline.
