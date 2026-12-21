# CRITIC review — week13_n1_critic_validity (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 4595, "output_tokens": 339, "seconds": 435, "evidence": ["docs/BENCHMARK.md::## 1. The demo system::## 3. Protocol", "docs/checks/week13_handtest.txt"]}

## Prompt

TASK: Review my fault-injection design for validity problems.
INPUT: Fault list, methods, ground-truth schema, taxonomy mapping (docs/BENCHMARK.md sections 1-2) and, for every fault, the log lines the shop actually wrote during one hand-run of the injector (below).
CONSTRAINTS: Find faults that are indistinguishable in logs, ambiguous ground truth, faults whose logs reveal the answer trivially (a log line literally naming the injected fault), unrealistic symptoms, and anything that makes the benchmark too easy or impossible. Findings table and verdict.
OUTPUT: findings table (fault | severity Major/Minor | finding | suggested fix) and verdict.
DONE-WHEN: each Major issue is fixed or documented.


## Output

| Fault | Severity | Finding | Suggested Fix |
|-------|----------|---------|---------------|
| net_delay | Major | Identical symptoms to db_down (slow requests, pool timeouts) and no unique log lines | Add unique log lines for net_delay, such as "network latency detected" or "slow round trip" |
| bad_config | Major | Shared symptoms with db_down, cpu_stress, and others; only one explicit line | Add more unique log lines for bad_config, such as "DNS resolution failed" or "host not found" |
| pool_exhaust | Major | Shared symptoms with db_down, cpu_stress, and others; only one explicit line | Add more unique log lines for pool_exhaust, such as "statement timeout" or "connection timeout" |
| cpu_stress | Minor | No unique log lines; only a WARNING about CPU throttling | Add a unique log line for cpu_stress, such as "CPU usage exceeded 90%" |
| oom | Minor | Only log lines are Docker events, which may not be accessible in all environments | Add more log lines within the app to indicate OOM, such as "Out of memory" or "Memory exhausted" |

**Strengths:**
1. The benchmark has a clear structure and well-defined categories for faults.
2. The ground truth is well-defined and checked with tests.
3. The log lines are detailed and provide enough information to distinguish between faults.

**Verdict:** APPROVE WITH CHANGES

**Most important fix:** Add unique log lines for net_delay, bad_config, and pool_exhaust to ensure they can be distinguished from other faults.
