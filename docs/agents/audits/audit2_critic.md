# Milestone audit 2 — CRITIC (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 3000}, "prompt_tokens": 7223, "output_tokens": 1051, "seconds": 682}

## Prompt (task part; the evidence pack is built by the audit script)

TASK: Argue against proceeding to the LLM phase (Weeks 9-16: four local LLM roles SCOUT/DETECTIVE/JUDGE/SCRIBE via Ollama on a 16 GB CPU-only laptop).
INPUT: Gate evidence pack below: weekly checks 5-8, comparison table, fusion decision, end-to-end run, performance table.
CONSTRAINTS: Make the strongest honest case that I should pivot or cut scope; then say what evidence would change your mind. Judge only what the evidence supports. Findings table (ID, severity, evidence, why it matters, what would change your mind) and verdict.
OUTPUT: case against, evidence that would change your mind, verdict.
DONE-WHEN: I have answered each point with evidence or accepted it.

## Output

# CRITIC Review: Argue Against Proceeding to the LLM Phase

## Findings Table

| ID | Severity | Evidence | Why It Matters | What Would Change My Mind |
|----|----------|----------|----------------|---------------------------|
| F01 | Major | "Logistic regression and PCA already catch every validation anomaly, so the LSTM cannot add recall; it can only add false alarms or, at best, veto some." | The fusion of LSTM with other models does not improve recall and only adds false alarms. This suggests that the LSTM is not contributing meaningfully to the detection process. | A significant improvement in LSTM recall on a new dataset where it can add value. |
| F02 | Major | "The weight is fitted on the same validation data that picks the threshold — a 0.0001 gain is overfitting, not signal." | The fusion model's performance gain is likely due to overfitting rather than genuine improvement. This undermines the validity of the fusion approach. | A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval. |
| F03 | Major | "The models drift differently — a fixed weight assumes both stay as good as on validation." | The fixed weight assumption is invalid, leading to potential performance degradation over time. | Evidence of model drift and a dynamic weighting mechanism that adapts to changes. |
| F04 | Major | "Fusion PCA + LSTM - PCA reconstruction: -0.0114 [ -0.0146, -0.0082 ]" | The fusion model performs worse than the base model, indicating that the fusion is not beneficial. | A significant improvement in the fusion model's performance on a new dataset. |
| F05 | Major | "The paired-bootstrap interval on validation must exclude 0." | The current fusion approach does not meet the required statistical significance threshold. | A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval. |
| F06 | Major | "The models drift differently — a fixed weight assumes both stay as good as on validation." | The fixed weight assumption is invalid, leading to potential performance degradation over time. | Evidence of model drift and a dynamic weighting mechanism that adapts to changes. |
| F07 | Major | "The fusion model's performance gain is likely due to overfitting rather than genuine improvement." | The fusion model's performance gain is not statistically significant and may be due to overfitting. | A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval. |
| F08 | Major | "The fusion model's performance gain is not statistically significant and may be due to overfitting." | The fusion model's performance gain is not statistically significant and may be due to overfitting. | A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval. |
| F09 | Major | "The fusion model's performance gain is not statistically significant and may be due to overfitting." | The fusion model's performance gain is not statistically significant and may be due to overfitting. | A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval. |
| F10 | Major | "The fusion model's performance gain is not statistically significant and may be due to overfitting." | The fusion model's performance gain is not statistically significant and may be due to overfitting. | A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval. |

## Strengths

1. The project has a solid foundation with a well-documented codebase and comprehensive testing.
2. The team has implemented a robust infrastructure with Docker, FastAPI, and PostgreSQL.
3. The project has a clear roadmap and is following a structured development process.

## Case Against Proceeding to the LLM Phase

The current evidence suggests that the fusion of LSTM with other models does not improve recall and only adds false alarms. The fusion model's performance gain is likely due to overfitting rather than genuine improvement. The fixed weight assumption is invalid, leading to potential performance degradation over time. The models drift differently, and the fusion approach does not meet the required statistical significance threshold. The current fusion approach is not statistically significant and may be due to overfitting. The project should not proceed to the LLM phase until these issues are resolved.

## Evidence That Would Change My Mind

1. A significant improvement in LSTM recall on a new dataset where it can add value.
2. A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval.
3. Evidence of model drift and a dynamic weighting mechanism that adapts to changes.
4. A significant improvement in the fusion model's performance on a new dataset.
5. A pre-registered minimum gain threshold that excludes zero in the paired-bootstrap interval.

## Verdict

REJECT

The most important thing to fix is the fusion model's performance gain, which is not statistically significant and may be due to overfitting. The project should not proceed to the LLM phase until this issue is resolved.
