# CRITIC review — week15_p1_critic_chaos (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 1701, "output_tokens": 668, "seconds": 775, "evidence": ["docs/RELIABILITY.md::## Design in one picture::## Chaos results", "docs/RELIABILITY.md::## Platform chaos tests::"]}

## Prompt

TASK: Identify failure scenarios my chaos tests did not cover.
INPUT: Architecture summary (docs/RELIABILITY.md design section) and the five scenario results in the evidence.
CONSTRAINTS: Propose 8 more realistic scenarios (slow dependencies, partial failures, clock jumps, duplicate delivery, poisoned queue messages, huge model output, model directory full, database connection exhaustion). Rank by likelihood x impact with the expected symptom. No code.
OUTPUT: ranked list.
DONE-WHEN: I have run the top three and recorded outcomes.


## Output

Here are 8 additional realistic failure scenarios, ranked by likelihood x impact with the expected symptom:

1. **Slow Redis (Likelihood: High, Impact: High)**  
   - **Symptom:** Ingest batches are delayed, leading to increased latency and potential timeouts.  
   - **Why it matters:** Redis is a critical component for queue management, and slow performance can bottleneck the entire ingestion process.

2. **Partial Redis Failure (Likelihood: Medium, Impact: High)**  
   - **Symptom:** Some batches are not enqueued or processed correctly, leading to data inconsistencies.  
   - **Why it matters:** Partial failures can result in some batches being lost or duplicated, undermining the reliability guarantees.

3. **Clock Jumps (Likelihood: Medium, Impact: Medium)**  
   - **Symptom:** The `processed_at` timestamp may be incorrect, leading to incorrect batch processing or reprocessing.  
   - **Why it matters:** Clock jumps can cause the system to misinterpret the state of batches, leading to potential reprocessing or missed processing.

4. **Duplicate Delivery (Likelihood: Medium, Impact: Medium)**  
   - **Symptom:** Duplicate batches are processed, leading to redundant data and potential inconsistencies.  
   - **Why it matters:** Duplicate delivery can result in redundant data and increased processing load, which can affect the system's reliability and performance.

5. **Poisoned Queue Messages (Likelihood: Low, Impact: High)**  
   - **Symptom:** The worker fails to process certain batches, leading to retries and potential data loss.  
   - **Why it matters:** Poisoned messages can cause the system to enter a state where it cannot process certain batches, leading to data loss and increased recovery time.

6. **Huge Model Output (Likelihood: Low, Impact: Medium)**  
   - **Symptom:** The model output is too large, leading to memory issues or increased processing time.  
   - **Why it matters:** Large model outputs can cause memory issues and increase the time required to process batches, affecting the system's performance.

7. **Model Directory Full (Likelihood: Low, Impact: Medium)**  
   - **Symptom:** The model directory runs out of space, leading to failed model loading or processing.  
   - **Why it matters:** A full model directory can prevent the system from loading or processing models, leading to service disruptions.

8. **Database Connection Exhaustion (Likelihood: Low, Impact: High)**  
   - **Symptom:** The database connection pool is exhausted, leading to failed connections and potential data loss.  
   - **Why it matters:** Connection exhaustion can prevent the system from accessing the database, leading to data loss and service disruptions.

**Strengths:**  
- The system has robust mechanisms for handling retries and idempotency, ensuring data consistency.  
- The use of Redis and Postgres as the source of truth for work status provides a solid foundation for reliability.  
- The sweeper thread and poison batch handling demonstrate a good understanding of failure recovery.

**Verdict:** APPROVE WITH CHANGES  
**Most Important Fix:** Implement comprehensive testing for slow Redis and partial Redis failures to ensure the system can handle these scenarios without data loss or inconsistencies.
