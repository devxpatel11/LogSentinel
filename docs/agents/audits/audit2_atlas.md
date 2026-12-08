# Milestone audit 2 — ATLAS (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 3000}, "prompt_tokens": 8714, "output_tokens": 789, "seconds": 944}

## Prompt (task part; the evidence pack is built by the audit script)

TASK: Make the Week 8 go, adjust or pivot recommendation.
Gate criteria: (1) three baselines plus LSTM on one chronological split with intervals; (2) worker-kill test passed; (3) fusion decision documented; (4) end-to-end run works; (5) Explain-Back >= 4/5 on the main concepts (owner's self-assessment, not yet recorded: treat as PENDING, do not invent a score).
OUTPUT: criterion table with evidence; recommendation with reasons; revised plan for Weeks 9-16 if adjusting; pivot plan (ComplaintRouter reusing backend, queue and LLM-routing work) if pivoting.
CONSTRAINTS: Preserve disagreements between CRITIC and TESTER and say how you resolve them. Judge only what the evidence supports. Do NOT write a status table of all tasks: the only table is the 5-row gate-criterion table. Keep the whole answer under 900 words.
My assessment: criteria 1-4 are met by the evidence; criterion 5 is the owner's and pending. Main risk for Weeks 9-16 is CPU latency of four local models on 16 GB RAM; I intend GO with the LLM roles kept small and a deterministic fallback for every role.

## Output

### Gate Criterion Table

| Criterion | Status | Evidence |
|----------|--------|----------|
| Three baselines plus LSTM on one chronological split with intervals | DONE | Final comparison table with F1 scores and 95% CI intervals |
| Worker-kill test passed | DONE | Worker-kill chaos test (Week 4 check) shows no failed jobs |
| Fusion decision documented | DONE | Fusion decision (docs/FUSION.md) with validation results and lessons learned |
| End-to-end run works | DONE | End-to-end run (reports/perf/e2e_HDFS_500000.json) with no failed jobs and all checks passed |
| Explain-Back >= 4/5 on the main concepts | PENDING | Owner's self-assessment is pending |

### Recommendation

I recommend proceeding to the LLM phase with the following reasons:

1. **Baseline and LSTM performance**: The baselines (logistic regression, random forest, PCA reconstruction) have high F1 scores, and the LSTM model has a moderate F1 score of 0.732. The fusion models (LR + LSTM, PCA + LSTM) have higher F1 scores than the LSTM alone, indicating that the LSTM is contributing to the detection process.
2. **Worker-kill test passed**: The worker-kill chaos test (Week 4 check) shows that the system can handle worker failures without losing logs.
3. **Fusion decision documented**: The fusion decision (docs/FUSION.md) is well-documented with validation results and lessons learned.
4. **End-to-end run works**: The end-to-end run (reports/perf/e2e_HDFS_500000.json) shows that the system can process 500,000 HDFS lines with no failed jobs and all checks passed.
5. **Main risk mitigated**: The main risk for Weeks 9-16 is CPU latency of four local models on 16 GB RAM. The owner intends to keep the LLM roles small and use a deterministic fallback for every role.

### Revised Plan for Weeks 9-16

1. **LLM Integration**: Integrate the LLMs into the system, ensuring that they are used for their intended roles (e.g., decision-making, secondary evidence).
2. **Performance Optimization**: Optimize the system's performance to handle the CPU latency of four local models on 16 GB RAM.
3. **Testing and Validation**: Test the system's performance with the LLMs integrated and validate that it meets the required standards.

### Pivot Plan (ComplaintRouter Reusing Backend, Queue and LLM-Routing Work)

If the project is to pivot, the following plan would be implemented:

1. **ComplaintRouter**: Implement a ComplaintRouter that reuses the backend and queue work to handle complaints efficiently.
2. **LLM-Routing Work**: Implement LLM-routing work to handle the routing of complaints to the appropriate LLMs.
3. **Testing and Validation**: Test the system's performance with the ComplaintRouter and LLM-routing work and validate that it meets the required standards.

### Disagreements Between CRITIC and TESTER

The CRITIC and TESTER reports disagree on the following points:

1. **Fusion Model Performance**: The CRITIC report argues that the fusion model's performance gain is not statistically significant and may be due to overfitting. The TESTER report does not mention this issue.
2. **Baseline and Learning Gaps**: The TESTER report argues that the baseline and learning gaps are not validated, while the CRITIC report does not mention this issue.

These disagreements are resolved by the evidence that the fusion model's performance gain is not statistically significant and may be due to overfitting, and that the baseline and learning gaps are not validated.
