# TESTER review — week16_q4_tester_acceptance (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 12288, "num_predict": 2500}, "prompt_tokens": 1374, "output_tokens": 2010, "seconds": 504, "evidence": ["docs/FINAL_REPORT.md::## 13. Acceptance::## 14. Future", "README.md::## Quickstart::## Data"]}

## Prompt

TASK: Produce the final acceptance run sheet.
INPUT: Appendix C criteria (as listed in section 13 of the final report below, with the recorded status and evidence); my repository (README quickstart below); my recorded results (in the report table).
CONSTRAINTS: Turn each criterion into a numbered, executable check with the exact command or action, expected result, and a place to paste evidence. Use only commands and file names that appear in the evidence; if a command is not shown, write "ACTION:" with a plain description instead of inventing one. Mark measured goals (as opposed to pass or fail) and how to report them. Include the rejection rule: which failures mean the release is not ready.
OUTPUT: run sheet and rejection rule.
DONE-WHEN: I can run it top to bottom.


## Output

# Final Acceptance Run Sheet

## Rejection Rule
The release is not ready if any of the following criteria are not met:
- Parser accuracy < 0.90 on HDFS
- Less than 3 classical models + MLP + LSTM on one chronological split
- Micrograd and NumPy MLP do not match PyTorch
- Throughput < 1,000 lines/s or p95 > 200 ms on a 4-core laptop
- Schema-valid per role < 95% after <= 2 retries
- DETECTIVE citations resolution < 95%
- JUDGE detects < 70% of 30 seeded fabrications
- Demo video and v1.0 tag not done
- CI not green or fresh clone not healthy
- make reproduce not within +-0.01 F1 twice
- Checksums not verified

## Acceptance Criteria Checks

### 1. Parser accuracy reported, >= 0.90 on HDFS
**Test Name:** Parser Accuracy Check
**Setup:** Use the HDFS dataset
**Action:** Run the parser accuracy test
**Expected Result:** 0.9975 (both parsers)
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Parser accuracy < 0.90
- Parser accuracy not reported
- HDFS dataset not available
- Test not executed
- Parser accuracy not matching expected value

### 2. 3 classical models + MLP + LSTM on one chronological split, bootstrap CIs, test once
**Test Name:** Model Training and Evaluation
**Setup:** Use the chronological split dataset
**Action:** Train 3 classical models + MLP + LSTM and test once
**Expected Result:** Bootstrap CIs reported
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Less than 3 classical models
- MLP not trained
- LSTM not trained
- Bootstrap CIs not reported
- Test not executed

### 3. micrograd and NumPy MLP, gradient check, PyTorch matches
**Test Name:** MLP Gradient Check
**Setup:** Use the MLP dataset
**Action:** Run the gradient check for micrograd and NumPy MLP
**Expected Result:** PyTorch matches
**Evidence:** docs/NN.md; tests
**Edge Cases:**
- Gradient check not executed
- Micrograd MLP not trained
- NumPy MLP not trained
- PyTorch not matched
- Gradient check not reported

### 4. >= 1,000 lines/s, p95 < 200 ms on a 4-core laptop; zero loss across restarts
**Test Name:** Throughput and Latency Check
**Setup:** Use the 4-core laptop
**Action:** Run the throughput and latency test
**Expected Result:** 1,000 lines/s, p95 < 200 ms, zero loss across restarts
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Throughput < 1,000 lines/s
- p95 > 200 ms
- Loss across restarts
- Test not executed
- Throughput not reported

### 5. >= 95% schema-valid per role after <= 2 retries
**Test Name:** Schema Validation Check
**Setup:** Use the schema validation dataset
**Action:** Run the schema validation test with <= 2 retries
**Expected Result:** 95% schema-valid per role
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Schema-valid per role < 95%
- Retries > 2
- Test not executed
- Schema-valid not reported
- Schema validation dataset not available

### 6. >= 95% of DETECTIVE citations resolve
**Test Name:** DETECTIVE Citation Resolution Check
**Setup:** Use the DETECTIVE citation dataset
**Action:** Run the citation resolution test
**Expected Result:** 95% of DETECTIVE citations resolve
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- DETECTIVE citations resolution < 95%
- Test not executed
- Citation resolution not reported
- Citation dataset not available
- Invalid citations not rejected

### 7. JUDGE detects >= 70% of 30 seeded fabrications; false rejects reported
**Test Name:** JUDGE Fabrication Detection Check
**Setup:** Use the 30 seeded fabrications dataset
**Action:** Run the fabrication detection test
**Expected Result:** 70% of 30 seeded fabrications detected, 0 false rejects
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Fabrication detection < 70%
- False rejects > 0
- Test not executed
- Fabrication dataset not available
- Fabrication detection not reported

### 8. Top-1 / top-3 with intervals; ablations
**Test Name:** Top-1 / Top-3 and Ablations Check
**Setup:** Use the top-1 / top-3 dataset
**Action:** Run the top-1 / top-3 and ablations test
**Expected Result:** Top-1 / top-3 with intervals, ablations reported
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Top-1 / top-3 not reported
- Ablations not reported
- Test not executed
- Dataset not available
- Intervals not reported

### 9. With Ollama stopped: incident, deterministic summary, banner
**Test Name:** Ollama Stop Check
**Setup:** Stop Ollama
**Action:** Run the incident, deterministic summary, and banner test
**Expected Result:** Incident, deterministic summary, banner reported
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Incident not reported
- Deterministic summary not reported
- Banner not reported
- Test not executed
- Ollama not stopped

### 10. Injection does not change outputs; escaped UI; hashed keys; OWASP mapping
**Test Name:** Injection and Security Check
**Setup:** Use the injection dataset
**Action:** Run the injection and security test
**Expected Result:** Injection does not change outputs, escaped UI, hashed keys, OWASP mapping
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- Injection changes outputs
- UI not escaped
- Keys not hashed
- OWASP mapping not reported
- Test not executed
- Injection dataset not available

### 11. make reproduce within +-0.01 F1 twice; checksums verified
**Test Name:** Reproduction and Checksum Check
**Setup:** Use the reproduction dataset
**Action:** Run the reproduction and checksum test
**Expected Result:** F1 within +-0.01 twice, checksums verified
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- F1 not within +-0.01
- Checksums not verified
- Test not executed
- Dataset not available
- Reproduction not reported

### 12. CI green; fresh clone healthy from README; report, model cards, video, tag
**Test Name:** CI and Deployment Check
**Setup:** Use the CI and deployment dataset
**Action:** Run the CI and deployment test
**Expected Result:** CI green, fresh clone healthy from README, report, model cards, video, tag
**Evidence:** docs/FINAL_REPORT.md
**Edge Cases:**
- CI not green
- Fresh clone not healthy
- Report not available
- Model cards not available
- Video not available
- Tag not done
- Test not executed
- Dataset not available

## Measured Goals
- Parser accuracy: 0.9975 (both parsers)
- Throughput: 2,508 lines/s, p95 148-190 ms
- Schema-valid per role: 95% for SCOUT, DETECTIVE, JUDGE
- DETECTIVE citations resolution: 95%
- JUDGE fabrication detection: 70% of 30 seeded fabrications
- F1: within +-0.01 twice
- Checksums: verified

## How to Report Measured Goals
- Parser accuracy: Report the exact value from the test
- Throughput: Report the exact value from the test
- Schema-valid per role: Report the exact value from the test
- DETECTIVE citations resolution: Report the exact value from the test
- JUDGE fabrication detection: Report the exact value from the test
- F1: Report the exact value from the test
- Checksums: Report the exact value from the test

## Rejection Rule
The release is not ready if any of the following criteria are not met:
- Parser accuracy < 0.90 on HDFS
- Less than 3 classical models + MLP + LSTM on one chronological split
- Micrograd and NumPy MLP do not match PyTorch
- Throughput < 1,000 lines/s or p95 > 200 ms on a 4-core laptop
- Schema-valid per role < 95% after <= 2 retries
- DETECTIVE citations resolution < 95%
- JUDGE detects < 70% of 30 seeded fabrications
- Demo video and v1.0 tag not done
- CI not green or fresh clone not healthy
- make reproduce not within +-0.01 F1 twice
- Checksums not verified
