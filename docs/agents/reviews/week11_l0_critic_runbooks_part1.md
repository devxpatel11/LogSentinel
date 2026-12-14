# CRITIC review — week11_l0_critic_runbooks_part1 (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 4892, "output_tokens": 554, "seconds": 625, "evidence": ["runbooks/app-event-loop-blocked-01.md", "runbooks/app-memory-growth-01.md", "runbooks/app-restart-mid-traffic-01.md", "runbooks/app-slow-all-endpoints-01.md", "runbooks/app-worker-died-01.md", "runbooks/clock-skew-01.md", "runbooks/config-after-deploy-01.md", "runbooks/config-env-01.md", "runbooks/dep-http-5xx-01.md", "runbooks/dep-retry-storm-01.md", "runbooks/dep-timeout-01.md", "runbooks/disk-enospc-01.md", "runbooks/docker-cpu-limit-01.md", "runbooks/docker-disk-usage-01.md", "runbooks/docker-dns-compose-01.md", "runbooks/docker-oom-killed-01.md", "runbooks/docker-restart-policy-01.md", "runbooks/hdfs-block-replication-01.md", "runbooks/hdfs-datanode-dead-01.md", "runbooks/java-gc-01.md", "runbooks/linux-oom-killer-01.md"]}

## Prompt

TASK: Review my runbook chunks for factual and safety problems.
INPUT: the runbook chunks below (front matter: id, component, kind, title, source_url; sections Symptoms / Probable causes / Checks / Safe remediation). Part 1 of 2.
CONSTRAINTS: Flag statements you believe are wrong or unsafe (for example remediation that deletes data, restarts without checking, or disables safety settings), claims without a source, vague chunks and overlaps between chunks. Mark anything you cannot verify as "unverified". Do not invent sources. Severity: Major (wrong or unsafe; must be fixed) or Minor. Quote the exact phrase you object to.
OUTPUT: a findings table (chunk id | severity | quoted phrase | problem | suggested fix) and a one-line verdict.
DONE-WHEN: every Major item is listed with a quoted phrase.


## Output

| chunk id | severity | quoted phrase | problem | suggested fix |
|----------|----------|----------------|--------|----------------|
| app-worker-died-01.md | Major | "Automatic worker restarts keep the service up but do not remove the cause." | This statement is misleading and unsafe. It implies that automatic restarts are a sufficient solution, which can lead to prolonged service instability and potential data loss. | Clearly state that automatic restarts are a temporary measure and emphasize the need to identify and resolve the root cause. |
| app-slow-all-endpoints-01.md | Major | "Stop the process competing for CPU only after confirming what it is, or raise the limit." | This is vague and could lead to incorrect actions. It does not specify how to confirm what the process is or how to raise the limit. | Provide specific steps on how to identify the competing process and how to adjust the CPU limit. |
| docker-cpu-limit-01.md | Major | "Adding replicas on an already saturated host does not help." | This is an incorrect statement. Adding replicas can help distribute the load and alleviate CPU contention. | Correct the statement to reflect that adding replicas can be a viable solution when the host is saturated. |
| docker-disk-usage-01.md | Major | "Volumes may hold data, so remove a volume only when you know its contents are disposable." | This is a dangerous statement. It could lead to accidental deletion of important data. | Clarify that volumes should be removed only after verifying the contents are safe to delete. |
| docker-oom-killed-01.md | Major | "Disabling the OOM killer is unsafe: the container then hangs instead." | This is an incorrect statement. Disabling the OOM killer is not a recommended practice and can lead to system instability. | Correct the statement to reflect that disabling the OOM killer is not a safe solution and suggest alternative approaches. |
| docker-restart-policy-01.md | Major | "A restart policy only hides crashes; use it for resilience, not as the fix." | This is a misleading statement. It implies that restart policies are not useful, which is not true. | Clarify that restart policies are a useful tool for resilience but should not be used as a substitute for fixing the root cause. |

**Strengths**: The runbook chunks are well-structured, provide clear symptoms, probable causes, checks, and safe remediations. They are comprehensive and cover a wide range of issues.

**Verdict**: APPROVE WITH CHANGES  
**Most important fix**: Clarify that automatic worker restarts are a temporary measure and emphasize the need to identify and resolve the root cause.
