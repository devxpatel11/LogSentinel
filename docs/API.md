# LogSentinel HTTP API (v1) — contract

Machine-readable contract: `docs/openapi.json` (regenerate with `python scripts/export_openapi.py`;
live at `http://localhost:8000/docs` and `/openapi.json`). Base URL in development:
`http://localhost:8000`.

## Conventions

- **Authentication:** every `/v1/*` endpoint needs `X-API-Key: <key>` (create one with
  `python scripts/create_api_key.py --name NAME`). `/health*` is open.
- **Request ID:** every response carries `X-Request-ID`. Send your own (8–64 characters of
  `A-Z a-z 0-9 -`) to correlate client and server logs; anything else is replaced.
- **Rate limit:** 600 requests per minute per key (setting `RATE_LIMIT_PER_MINUTE`), fixed
  one-minute windows. Responses to limited endpoints include `X-RateLimit-Limit` and
  `X-RateLimit-Remaining`; a 429 includes `Retry-After` (seconds).
- **Errors** always have this shape (no stack traces, paths or SQL, ever):

```json
{"error": {"code": "validation_error", "message": "Request body violates ingest limits.",
           "request_id": "4f0c...", "details": [{"loc": ["events", 0, "line"], "msg": "..."}]}}
```

`details` appears only for 422 and lists field locations and messages, never the submitted values.

| Status | `code` | When |
|------|------|------|
| 400 | `bad_request` | Body cannot be decoded (e.g. not UTF-8) |
| 401 | `unauthorized` | Missing, malformed, unknown or revoked API key (same message for all) |
| 404 | `not_found` | Unknown path |
| 405 | `method_not_allowed` | Wrong HTTP method |
| 409 | `conflict` | Idempotency key reused with a different payload |
| 413 | `payload_too_large` | Request body over 2 MB (checked from `Content-Length` or while streaming) |
| 422 | `validation_error` | Invalid JSON shape or types, or a limit below exceeded |
| 429 | `rate_limited` | Over the per-key limit; retry after `Retry-After` seconds |
| 500 | `internal_error` | Unexpected server error (details only in the server log, by `request_id`) |
| 503 | `service_unavailable` | Rate limiter down while configured to fail closed |

**Why 413 for the body but 422 for the other limits?** 413 is the transport-level answer: the
server refuses to read a body that large at all, before parsing. Events-per-batch and line length
are properties of a body that was read and parsed, so they are validation errors (422) that can
point at the exact field (`events[17].line`).

## Endpoints

### `GET /health` — liveness (no auth)
`200 {"status": "ok", "version": "0.1.0"}`. Touches no dependency.

### `GET /health/ready` — readiness (no auth)
`200 {"status": "ok", "database": "ok"}` or `503 {"status": "unavailable", "database": "down"}`.

### `GET /v1/whoami` — check a key (auth, rate-limited)
`200 {"api_key_id": 1, "name": "demo"}`; errors 401, 429.

### `POST /v1/ingest` — ingest a batch of log lines (auth, rate-limited)

Request (`Content-Type: application/json`):

```json
{
  "source": "hdfs-node-1",
  "idempotency_key": "2026-12-06T10:00:00Z-batch-0001",
  "events": [
    {"ts": "2026-12-06T09:59:58Z", "line": "081109 203615 148 INFO dfs.DataNode$PacketResponder: ..."}
  ]
}
```

| Field | Rule (violations → 422 unless noted) |
|------|------|
| `source` | 1–200 chars, `A-Z a-z 0-9 . _ -`; created on first use, scoped to the API key |
| `idempotency_key` | 1–128 chars; unique per (key's) source |
| `events` | 1–1,000 items |
| `events[].ts` | ISO 8601 **with timezone**; not more than 5 minutes in the future |
| `events[].line` | 1 to 8,192 **bytes** in UTF-8 (not characters); no NUL character |
| unknown fields | rejected (catches typos such as `sorce`) |
| whole body | ≤ 2 MB → otherwise **413** |

Response `202 Accepted`:

```json
{"accepted": 1, "batch_id": "6b1f0c1e-7d0e-4d8e-9a39-2a9b5f0f6a11"}
```

**Idempotency.** Sending the same `(source, idempotency_key)` again with the same body returns the
*original* acknowledgement (same `batch_id`), stores nothing, and adds the header
`Idempotent-Replayed: true`. This makes retries after a timeout safe. Two identical requests at
the same moment are serialised by the database; exactly one stores the events. The same key with
a different body returns **409**.

Lines pass through `redact()` before storage (task C2; see `docs/SECURITY.md`).
Errors: 400, 401, 409, 413, 422, 429; a 500/503 means nothing was accepted, so resend the same
batch with the same idempotency key.

**Accepted is not processed (Week 4).** `202` means the batch is durably stored. Parsing (template
assignment) happens afterwards in the worker (`process_batch`, RQ queue `ingest`); the batch is
processed when `ingest_batches.processed_at` is set, normally within a second, at most ~2 minutes
after a worker or Redis failure (see `docs/RELIABILITY.md`).

```bash
KEY=$(python scripts/create_api_key.py --name demo)
curl -s -X POST localhost:8000/v1/ingest -H "X-API-Key: $KEY" \
     -H "Content-Type: application/json" -d @tests/data/batch_small.json
```

### `GET /v1/runbooks/search` — search the runbook corpus (auth, rate-limited; Week 11, L1)

Query: `q` (1–500 characters, the text to match), `k` (1–20, default 5). The query is embedded
with `nomic-embed-text` (Ollama) and compared with the stored runbook chunks by cosine similarity
(pgvector). This endpoint is a debugging aid: it uses the embedding score only; the analysis
pipeline uses the hybrid score and the cut-off described in `docs/RAG.md`.

```json
{"query": "could not extend file: No space left on device",
 "hits": [{"id": "pg-disk-full-01", "title": "Database data disk full (No space left on device)",
           "component": "postgresql",
           "source_url": "https://www.postgresql.org/docs/current/diskusage.html",
           "distance": 0.281424, "similarity": 0.718576}]}
```

In Docker Compose the API reaches Ollama on the host at `host.docker.internal:11434`
(`OLLAMA_API_BASE_DOCKER` overrides it).

Errors: 401, 422, 429; **503** `embeddings_unavailable` when Ollama cannot be reached.

