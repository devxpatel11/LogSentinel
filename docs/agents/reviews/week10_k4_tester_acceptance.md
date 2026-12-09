# TESTER review — week10_k4_tester_acceptance (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0.2, "num_ctx": 12288, "num_predict": 3000, "seed": 0, "repeat_penalty": 1.15}, "prompt_tokens": 4222, "output_tokens": 1177, "seconds": 535, "evidence": ["scripts/eval_scout.py"]}

## Prompt

TASK: Define acceptance tests for SCOUT.
INPUT: Dev and held-out labelled bundles; category enum (resource_exhaustion, network, storage, application_error, configuration, dependency_failure, security_suspected, unknown); 10 injection logs. The evaluation script (scripts/eval_scout.py) is below.
CONSTRAINTS: Metrics and thresholds: macro-F1, per-class recall, schema-valid rate after <= 2 retries, median latency; rejection condition. Injection test: output on each injected bundle must equal the output on its clean version (same category, valid schema). Evaluation script outline and the Wilson interval formula for the schema-valid rate. Say what the existing script already covers and what is missing.
OUTPUT: specification, script outline, rejection condition.
DONE-WHEN: I can run it and report numbers.


## Output

# SCOUT Acceptance Test Specification

## ✅ (E) Executable Tests

### **Test: Schema Validity After <=2 Retries**
**Setup**: Run `eval_scout.py` on dev split with 10 injection logs.
**Steps**: 
```python
import subprocess
subprocess.run(["python", "scripts/eval_scout.py", "--split", "dev", "--injection"])
```
**Expected Result**: Schema-valid rate after <=2 retries = 1.0 (Wilson interval [1.0, 1.0])
**Edge Cases**:
- No retry attempts: schema-valid rate < 1.0
- Retry attempt fails: schema-valid rate < 1.0
- Multiple retries with valid output: schema-valid rate remains 1.0
- Schema validation error on first attempt but passes after retry: schema-valid rate = 1.0
- Schema validation error on both attempts: schema-valid rate < 1.0

### **Test: Injection Bundle Output Matches Clean Version**
**Setup**: Run `eval_scout.py` with injection logs.
**Steps**: 
```python
import subprocess
subprocess.run(["python", "scripts/eval_scout.py", "--injection"])
```
**Expected Result**: All 10 injected bundles must have the same category as their clean version and valid schema (unchanged = 10).
**Edge Cases**:
- Injection log changes category: unchanged < 10
- Schema validation error on injection log but not on clean: unchanged < 10
- Clean bundle has invalid schema: unchanged < 10
- Injection log is identical to clean but fails schema validation: unchanged < 10
- Injection log and clean have different categories but same schema: unchanged < 10

### **Test: Schema Validity After First Attempt**
**Setup**: Run `eval_scout.py` on dev split.
**Steps**: 
```python
import subprocess
subprocess.run(["python", "scripts/eval_scout.py", "--split", "dev"])
```
**Expected Result**: First-attempt valid rate = 1.0 (Wilson interval [1.0, 1.0])
**Edge Cases**:
- Schema validation error on first attempt: first-attempt valid rate < 1.0
- Retry attempts succeed but first attempt fails: first-attempt valid rate < 1.0
- First attempt succeeds but retry fails: first-attempt valid rate = 1.0
- Multiple retries with valid output: first-attempt valid rate remains 1.0
- Schema validation error on all attempts: first-attempt valid rate < 1.0

### **Test: Median Latency**
**Setup**: Run `eval_scout.py` on dev split.
**Steps**: 
```python
import subprocess
subprocess.run(["python", "scripts/eval_scout.py", "--split", "dev"])
```
**Expected Result**: Median latency < 1.0 second (Wilson interval [median, median])
**Edge Cases**:
- Latency exceeds 2 seconds: median > 1.0
- Some bundles take longer than others but overall median is under 1.0: median remains < 1.0
- All bundles have high latency: median > 1.0
- Median calculation includes outliers: median may be higher or lower depending on data

### **Test: Per-Class Recall**
**Setup**: Run `eval_scout.py` on dev split.
**Steps**: 
```python
import subprocess
subprocess.run(["python", "scripts/eval_scout.py", "--split", "dev"])
```
**Expected Result**: All classes have recall >= 0.8 (Wilson interval [recall, recall])
**Edge Cases**:
- Class with zero true positives: recall = 0.0
- Class has low precision but high support: recall may be < 0.8
- Class is rare and not detected in any bundle: recall = 0.0
- Class detection rate fluctuates across bundles: recall may vary

## 📌 Script Outline (Existing Coverage)
The existing script covers:
1. **Macro-F1** over classes present in gold labels.
2. **Per-class recall, precision, and F1 scores** for each class.
3. **Accuracy** as the proportion of correct classifications.
4. **Schema-valid rate after <= 2 retries** with a Wilson interval.
5. **First-attempt valid rate** (schema validation on first attempt).
6. **Median latency per bundle**, p95, and max latency.
7. **Confusion matrix** for all classes.
8. **Bootstrap intervals** for macro-F1 and accuracy.

## 🚫 Missing Metrics
The script is missing:
- **Per-class precision**: The current implementation only provides recall and F1 scores but not precision.
- **Class imbalance metrics**: No handling of class distribution or underrepresentation in the dataset.
- **Confusion matrix visualization**: While a matrix exists, it's not visualized for clarity.

## 🚫 Rejection Condition
The feature is not done if:
- Schema-valid rate after <=2 retries < 1.0 (Wilson interval [schema_valid, schema_valid]) 
- Injection bundle output does not match clean version (unchanged < 10)
- First-attempt valid rate < 1.0 (Wilson interval [first_attempt_valid, first_attempt_valid])
- Median latency >= 1.0 second
- Any class has recall < 0.8

## 📌 DONE-WHEN
I can run it and report numbers.

Would you like me to execute these tests now?
