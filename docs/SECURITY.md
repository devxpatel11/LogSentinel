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

## Redaction (C2) — student task, NOT ACTIVE YET

`app/core/redact.py` is the hook: the ingest endpoint calls `redact(line)` on every line before
storage. Until the student implements it (L0), it returns lines unchanged
(`REDACTION_IMPLEMENTED = False`). **Known gap: personal data in ingested lines is currently
stored as sent.** Do not ingest real user data until C2 is done.

To fill in when C2 is done:
- Patterns and their tags (`<EMAIL>`, `<IP>`, `<TOKEN>`).
- 30-line table result: __/15 redacted, __/15 unchanged; false positives __, false negatives __.
- Deliberately not redacted (and why), e.g. internal IPs needed for analysis.
- Regex redaction is best-effort. Known gaps from CRITIC's attack lines (IPv6, obfuscated
  addresses like `name [at] host`, tokens split by spaces, unicode look-alikes): ____.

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
