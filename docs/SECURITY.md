# Security notes (Week 2: C0, C2, C3, C4)

## Authentication (C0)

- **Key lifecycle.** *Create:* `scripts/create_api_key.py --name X` draws 32 random bytes from the
  OS CSPRNG (`secrets.token_urlsafe(32)`), prefixes `lsk_`, prints the key once.
  *Store:* only `sha256(key)` (hex) goes into `api_keys.key_hash`.
  *Check:* each request hashes the `X-API-Key` header and looks the hash up (unique index);
  revoked keys (`revoked_at IS NOT NULL`) are rejected. *Revoke:* `--revoke ID`; the row is
  kept for audit. If a key leaks: revoke it, create a new one, check access logs by `request_id`.
- **Why a fast hash is enough.** Human passwords are low-entropy, so they need slow, salted
  hashes (bcrypt/argon2) to resist dictionary attacks. A 256-bit random key has no dictionary;
  even billions of SHA-256 guesses per second never find it.
- **Timing attacks.** `==` on strings stops at the first differing character, so response time
  leaks how much of a guess was right. Secret comparisons use `hmac.compare_digest`, which takes
  the same time regardless of where the strings differ.
- **No existence oracle.** Missing, malformed, unknown and revoked keys all get the same
  `401 unauthorized` with the same message.
- **Never logged.** The access log records method, path (no query string), status, duration and
  request ID only. Tests assert the raw key and its hash appear in no log line and no table.

## Redaction (C2) — ACTIVE

`app/core/redact.py` → `redact(line) -> str`, a pure, deterministic function (no I/O, no LLM). The
ingest endpoint calls it on every line before storage; `tests/test_ingest.py::
test_real_redaction_before_storage` proves the stored row is redacted. Deterministic code, not an
LLM, because a privacy filter must be testable, repeatable, auditable, fast (≈ µs per line) and
must never send the data anywhere.

| Rule (in this order) | Example in → out |
|---|---|
| Labelled secrets: `Bearer`/`Basic` schemes, `password=`, `pwd:`, `secret=`, `client_secret=`, `api_key`, `access_token`, `auth_token`, `refresh_token`, `private_key` (also JSON `"api_key": "…"`) | `password=Hunter2!` → `password=<TOKEN>` |
| Self-describing tokens: JWT (`eyJ….….…`), LogSentinel keys (`lsk_…`), AWS key ids (`AKIA…`) | `lsk_q3Vt…` → `<TOKEN>` |
| E-mail addresses | `alice@example.com` → `<EMAIL>` |
| IPv6 (full or `::`-compressed), except `::1` | `2001:db8::1` → `<IP>` |
| Public IPv4 | `203.0.113.45` → `<IP>` |
| Hex strings of 32+ characters (session ids, hashes, keys) | `9f86d081…` → `<TOKEN>` |

Labels are kept and only values replaced, so lines stay readable for analysis. Specific rules run
first so, for example, the domain of an e-mail is not half-replaced by a later rule.

**30-line table (`tests/test_redact.py`, measured 2026-12-06):** 15/15 sensitive lines redacted
exactly as expected, 15/15 normal lines unchanged → **0 false negatives, 0 false positives** on the
table. Also checked: idempotent (`redact(redact(x)) == redact(x)`), deterministic, and an 8 KB line
100 times in < 1 s (no catastrophic backtracking).

**Deliberately NOT redacted, and why:**
- Internal IPv4 addresses (10/8, 172.16/12, 192.168/16, 127/8, 169.254/16). They identify cluster
  nodes (HDFS DataNodes are all `10.25x.x.x`), which root-cause analysis needs, and they do not
  identify a person. The list is explicit because Python's `ipaddress.is_private` also treats the
  documentation ranges (`203.0.113.0/24`, `198.51.100.0/24`) as private; that was found by the test
  table and would have leaked those addresses.
- HDFS block IDs, timestamps, ports, short hex (`0x0b1c2d3e`, 7-char commit ids), MAC addresses
  (device ids, not people, in this system).
- Bare numbers: a 4-digit PIN without a label cannot be told apart from a count.

**Best-effort, known gaps (CRITIC attack set: 15 should-redact + 10 must-not-change lines, results
`52 passed, 7 xfailed`; each gap is a strict xfail, so fixing one makes the test fail and forces this
list to be updated):**
- False negatives: obfuscated e-mail (`alice at example dot com`), unicode look-alikes
  (`example。com` with an ideographic full stop), secrets split by spaces, IPs spelled in words,
  unlabelled short secrets.
- False positives: software versions shaped like a public IPv4 (`2.7.1.0`), and text that is a
  valid IPv6 address (`1::5`).
- Not covered at all: names, postal addresses, phone numbers, national id numbers. If real user
  data is ingested, add rules and table lines first; regex redaction reduces risk, it does not
  guarantee anonymity.

## Rate limiting (C3)

- Fixed window per API key: `rl:{api_key_id}:{epoch_minute}`, default 600 requests/minute
  (`RATE_LIMIT_PER_MINUTE`). Above the limit: `429 rate_limited` with `Retry-After` (seconds to
  the end of the window) and `X-RateLimit-Limit` / `X-RateLimit-Remaining` headers.
- **When Redis is down: fail open (default, `RATE_LIMIT_FAIL_OPEN=true`).** Ingest availability
  matters more than strict limiting for a log collector: losing logs during an incident is worse
  than briefly accepting an unthrottled client. Authentication still applies, so only key holders
  benefit, and a warning is logged on every degraded decision. Set `RATE_LIMIT_FAIL_OPEN=false`
  to fail closed (`503 service_unavailable`) where abuse is the bigger risk.
- Known weakness: fixed windows allow up to 2x the limit across a window edge.

## Errors (C4)

- Every error uses `{"error": {"code", "message", "request_id"}}`; `X-Request-ID` on every
  response; validation details list only field location and message, never the submitted value.
- Unhandled exceptions return a generic `500 internal_error`; the stack trace goes to the server
  log only (tests check no trace, path or SQL appears in any error body).

## Transport and deployment

- Compose publishes ports on `127.0.0.1` only. Put TLS (a reverse proxy) in front before exposing
  the API beyond the laptop.
- Secrets live in `.env` (git-ignored); `.env.example` contains fake values only. CI uses a
  throwaway database password that exists only inside the CI service container.
- The API container runs as an unprivileged user (uid 10001).

## Model artefacts (I2)

**Risk.** Logistic regression is stored with joblib, i.e. Python **pickle**. Unpickling runs code
chosen by whoever wrote the file: loading a pickle from an untrusted source is equivalent to
running their program (scikit-learn "Model persistence" docs, security section). The PyTorch LSTM
is a `state_dict` loaded with `torch.load(..., weights_only=True)`, which refuses arbitrary objects.

**Controls** (code: `app/ml/serving.py`, `app/ml/registry.py`):

| Control | What it stops |
|---|---|
| Artefacts are created **only** by `ml/training/export_models.py` from this repository's own training code; never downloaded, never uploaded through the API | foreign pickles entering the system |
| Loaded **only** from `MODEL_DIR`; the registry path is resolved and must stay inside it (`resolve_artefact`, test S03) | `../` path tricks in a `model_versions` row |
| SHA-256 of `model.bin` recorded at registration and **checked before every load** (S03) | a file swapped or corrupted on disk after registration |
| The worker mounts `./models` **read-only**; the API container has no model mount at all | a compromised worker rewriting a model; the internet-facing process touching pickles |
| `meta.json` records the scikit-learn version; the loader refuses a mismatch (S13) | a pickle silently mis-loading under another library version |
| `models/` is git-ignored and excluded from the Docker build context | artefacts leaking into the image or the repository |
| Only `model_versions` rows written by an operator with DB access can activate a model; there is no API endpoint for it | remote model replacement |

**Residual risk.** Anyone who can write both `MODEL_DIR` and the `model_versions` table (i.e.
already has host + database access) can still plant a pickle with a matching checksum. Accepted for
a self-hosted single-operator tool; a signed-artefact scheme or skops format would close it.
