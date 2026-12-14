# CRITIC review — week11_l0_critic_runbooks_part2 (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 5207, "output_tokens": 467, "seconds": 346, "evidence": ["runbooks/logrotate-01.md", "runbooks/net-latency-db-01.md", "runbooks/nginx-413-01.md", "runbooks/pg-auth-01.md", "runbooks/pg-conn-refused-01.md", "runbooks/pg-disk-full-01.md", "runbooks/pg-host-resolve-01.md", "runbooks/pg-lock-wait-01.md", "runbooks/pg-long-transaction-01.md", "runbooks/pg-server-closed-01.md", "runbooks/pg-statement-timeout-01.md", "runbooks/pg-too-many-clients-01.md", "runbooks/pg-wal-disk-panic-01.md", "runbooks/pool-exhausted-01.md", "runbooks/pool-sizing-01.md", "runbooks/pool-stale-connections-01.md", "runbooks/rabbitmq-alarm-01.md", "runbooks/redis-conn-refused-01.md", "runbooks/redis-latency-01.md", "runbooks/redis-maxmemory-01.md", "runbooks/tls-cert-expired-01.md"]}

## Prompt

TASK: Review my runbook chunks for factual and safety problems.
INPUT: the runbook chunks below (front matter: id, component, kind, title, source_url; sections Symptoms / Probable causes / Checks / Safe remediation). Part 2 of 2.
CONSTRAINTS: Flag statements you believe are wrong or unsafe (for example remediation that deletes data, restarts without checking, or disables safety settings), claims without a source, vague chunks and overlaps between chunks. Mark anything you cannot verify as "unverified". Do not invent sources. Severity: Major (wrong or unsafe; must be fixed) or Minor. Quote the exact phrase you object to.
OUTPUT: a findings table (chunk id | severity | quoted phrase | problem | suggested fix) and a one-line verdict.
DONE-WHEN: every Major item is listed with a quoted phrase.


## Output

| chunk id | severity | quoted phrase | problem | suggested fix |
|----------|----------|----------------|--------|----------------|
| pg-conn-refused-01.md | Major | "Do not delete the data directory to 'fix' a server that will not start; find the reason in its log first." | This statement is misleading and could lead to data loss if the user incorrectly assumes the data directory is the issue. The correct approach is to check the server logs for the actual cause. | Clarify that the data directory should not be deleted without proper diagnosis and emphasize checking the server logs for the root cause. |
| pg-wal-disk-panic-01.md | Major | "Do not remove WAL files by hand; the server needs them to recover." | This is a correct statement, but it could be misinterpreted as a general rule. The statement should be more specific to the scenario where the WAL files are needed for recovery. | Specify that the WAL files should not be removed manually unless the server is in recovery mode and the files are no longer needed. |
| pool-exhausted-01.md | Major | "Enlarging the pool without that only moves the queue into the database." | This statement is incorrect. Enlarging the pool without addressing the root cause (slow or blocked queries) does not move the queue into the database; it may just delay the issue. | Clarify that enlarging the pool without fixing the root cause is not a solution and may lead to increased latency. |
| tls-cert-expired-01.md | Minor | "Monitor expiry dates with an alert weeks ahead." | This is a good practice, but it is not a specific action. The statement should be more actionable. | Suggest using a monitoring tool or script to alert administrators weeks before the certificate expires. |

**Strengths**: The runbook chunks are well-structured, provide clear symptoms, probable causes, checks, and safe remediations. They are comprehensive and cover a wide range of issues.

**Verdict**: APPROVE WITH CHANGES  
**Most important fix**: Clarify that the data directory should not be deleted without proper diagnosis and emphasize checking the server logs for the root cause in the `pg-conn-refused-01.md` chunk.
