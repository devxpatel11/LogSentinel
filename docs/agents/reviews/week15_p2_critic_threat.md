# CRITIC review — week15_p2_critic_threat (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 3984, "output_tokens": 895, "seconds": 2236, "evidence": ["docs/SECURITY.md::## Threat model summary::## Detailed notes", "docs/SECURITY.md::## Prompt injection (K4)::### Red team"]}

## Prompt

TASK: Perform an adversarial security review of LogSentinel.
INPUT: Architecture, docs/SECURITY.md draft (threat model summary with the OWASP Top 10 for LLM Applications 2026 mapping table, web basics checklist, resource limits), endpoint list: POST /v1/ingest, GET /v1/whoami, GET /v1/incidents, GET /v1/incidents/{id}, POST /v1/incidents/{id}/feedback, GET /v1/models, GET /v1/runbooks/search (all require an API key in a header; per-key rate limit); GET /health and GET /health/ready (public); /ui/login (GET form, POST api_key -> HMAC-signed session cookie: HttpOnly, SameSite=Strict, Secure when configured, path /ui), /ui/incidents, /ui/incidents/{id}, POST /ui/incidents/{id}/feedback and POST /ui/logout (signed CSRF token checked on these two POST forms). Live incident detection turns flagged sessions into incidents and enqueues LLM analysis (SCOUT -> DETECTIVE -> JUDGE; report built by code).
CONSTRAINTS: Assume an attacker controls log content and holds a valid ingest key. Identify the highest-risk abuse paths and their effects (data exposure, denial of service via huge prompts, misleading reports, UI script injection), and which mitigations are missing or untested. Describe attack ideas only as harmless test strings; no exploit code. Findings table (ID, severity Blocker/Major/Minor, finding, evidence, suggested fix) and verdict.
OUTPUT: findings table and verdict.
DONE-WHEN: every Major finding is fixed or recorded as an accepted risk.


## Output

| ID | Severity | Finding | Evidence | Why it Matters | Suggested Fix |
|----|----------|---------|----------|----------------|----------------|
| CRITIC-001 | Major | **Prompt Injection via Log Lines** | "SCOUT (and later DETECTIVE/JUDGE/SCRIBE) reads log lines. Anyone who can make a service write a log line can put text in front of the model." | An attacker with control over log content can inject malicious instructions into the model, leading to incorrect incident categorization or misleading reports. | Ensure all log lines are properly neutralized and validated before being processed by the model. |
| CRITIC-002 | Major | **Data Exposure via Unredacted Logs** | "Deterministic redaction **before storage** and again when bundles are built (`redact` + IP pseudonyms)" | If redaction is not properly implemented, sensitive data could be exposed in logs or incident reports. | Conduct thorough testing of redaction mechanisms and ensure all sensitive data is properly masked before storage. |
| CRITIC-003 | Major | **CSRF Token Vulnerability** | "signed CSRF token checked on these two POST forms" | If CSRF tokens are not properly generated or validated, an attacker could perform cross-site request forgery attacks. | Ensure CSRF tokens are unique, unpredictable, and validated on every POST request. |
| CRITIC-004 | Major | **Insecure Cookie Handling** | "HttpOnly, SameSite=Strict, Secure when configured" | If cookies are not properly configured, they could be vulnerable to XSS or session hijacking. | Ensure cookies are set with HttpOnly, SameSite=Strict, and Secure flags, and are only transmitted over HTTPS. |
| CRITIC-005 | Major | **Insecure Dependency Management** | "LiteLLM pinned exactly (1.82.7/1.82.8 were compromised releases)" | If dependencies are not properly managed, the system could be vulnerable to known vulnerabilities. | Regularly scan dependencies for vulnerabilities and ensure they are pinned to secure versions. |
| CRITIC-006 | Major | **Insecure API Key Handling** | "API keys hashed | SHA-256 of a 256-bit random key; constant-time compare" | If API keys are not properly hashed or compared, they could be vulnerable to brute-force attacks. | Ensure API keys are hashed using a secure algorithm and compared using constant-time functions. |
| CRITIC-007 | Major | **Insecure Rate Limiting** | "600 requests/min per key, 429 with Retry-After" | If rate limiting is not properly implemented, the system could be vulnerable to DDoS attacks. | Ensure rate limiting is enforced and that the system can handle high traffic without degradation. |
| CRITIC-008 | Major | **Insecure Output Handling** | "Output parsed as JSON and validated against Pydantic schemas (unknown fields rejected)" | If output is not properly validated, it could be vulnerable to injection attacks. | Ensure all output is validated against strict schemas and that unknown fields are rejected. |
| CRITIC-009 | Major | **Insecure Session Management** | "signed CSRF token checked on these two POST forms" | If session management is not properly implemented, the system could be vulnerable to session hijacking. | Ensure session tokens are securely generated, stored, and validated. |
| CRITIC-010 | Major | **Insecure Input Validation** | "Long-run collapse | 32+ identical characters become A...(x5000)" | If input validation is not properly implemented, the system could be vulnerable to injection attacks. | Ensure all input is properly validated and sanitized before being processed by the model. |

**Strengths:**
1. The system has a comprehensive threat model and addresses several OWASP Top 10 for LLM Applications 2026 risks.
2. The system has implemented rate limiting and secure cookie handling.
3. The system has a robust dependency management and security audit process.

**Verdict:** APPROVE WITH CHANGES

**Most Important Fix:** Ensure all log lines are properly neutralized and validated before being processed by the model to prevent prompt injection attacks.
