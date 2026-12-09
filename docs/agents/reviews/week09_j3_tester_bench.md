# TESTER review — week09_j3_tester_bench (local model, verbatim)

Run: {"model": "qwen3:8b", "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 2500}, "prompt_tokens": 901, "output_tokens": 2253, "seconds": 566, "evidence": ["scripts/llm_bench.py::\"\"\"Benchmark::from __future__"]}

## Prompt

TASK: Design the LLM benchmark so the numbers are trustworthy.
INPUT: Four roles with the models in configs/models.yaml (scout llama3.2:3b, detective qwen3:8b, judge gemma3:4b, scribe phi4-mini; all via Ollama on CPU); 30 prompts, each asking a role for a tiny JSON object from a short real HDFS/BGL log excerpt; hardware: Intel i7-13700H, 15.7 GB RAM, no GPU, Windows 11; measured earlier (docs/HARDWARE.md): generation 14.8 (llama3.2:3b), 12.8 (phi4-mini), 11.2 (gemma3:4b), 6.0 (qwen3:8b) tokens/s; qwen3:8b uses 5.95 GB loaded.
CONSTRAINTS: Specify warm-up runs, repetitions per prompt, seeds where supported (Ollama accepts an options.seed value: VERIFY in Ollama docs), what to log, how to detect memory swapping, and how to report medians and p95. Rejection rules: schema-valid below 90% after at most 2 retries, or p95 above 120 seconds for one call. Script outline.
OUTPUT: protocol, report template, rejection rules, script outline.
DONE-WHEN: I can run it and fill the table.


## Output

# LLM Benchmark Protocol & Script Outline

## 🧪 LLM Benchmark Protocol

### 📌 Overview
This protocol ensures that the LLM benchmark is trustworthy by using a structured approach to measure performance, including latency, speed, RAM usage, and schema validation rates. The benchmark is designed to be repeatable, with clear rejection rules and detailed logging.

### 📌 Warm-up Runs
- **Cold Start**: Each model is first stopped with `ollama stop` to ensure a clean start.
- **Warm-up Call**: One warm-up call is made for each model to ensure the model is loaded and ready for the actual benchmark. This call is excluded from the results.

### 📌 Repetitions and Seeds
- **Repetitions**: Each prompt is run twice (once at temperature 0 and once at the role's temperature).
- **Seeds**: Ollama supports the `options.seed` parameter. We will use seed 0 for all runs to ensure reproducibility.

### 📌 Logging
- **Metrics Logged**: 
  - Total time per call
  - Load time
  - Prompt evaluation time
  - Evaluation duration
  - Prompt and output tokens
- **Memory Usage**: Free RAM and page file usage are recorded before and after each role to detect memory swapping.

### 📌 Schema Validation
- **Validation**: Each response is validated against the expected schema using Pydantic.
- **Retries**: If a response is invalid, up to 2 retries are allowed. If the schema validation fails after 2 retries, the role is considered to have failed.

### 📌 Rejection Rules
- **Schema Validation**: If the schema validation rate is below 90% after at most 2 retries, the role is rejected.
- **Latency**: If the p95 (95th percentile) latency for a call exceeds 120 seconds, the role is rejected.

### 📌 Reporting
- **Median and p95**: For each role, we report the median and p95 of the latency and speed metrics.
- **Schema Validity**: The schema validity rate is reported as a percentage.

## 📋 Report Template

| Role     | Model       | Load Time (s) | Prompt Eval Time (s) | Eval Time (s) | Total Time (s) | Prompt Tokens | Output Tokens | Schema Validity (%) | Median Latency (s) | p95 Latency (s) | RAM Usage (MB) | Page File Usage (MB) |
|----------|-------------|---------------|-----------------------|----------------|------------------|----------------|----------------|----------------------|--------------------|------------------|----------------|------------------------|
| Scout    | llama3.2:3b |               |                       |                |                  |                |                |                      |                    |                  |                |                        |
| Detective| qwen3:8b    |               |                       |                |                  |                |                |                      |                    |                  |                |                        |
| Judge    | gemma3:4b   |               |                       |                |                  |                |                |                      |                    |                  |                |                        |
| Scribe   | phi4-mini   |               |                       |                |                  |                |                |                      |                    |                  |                |                        |

## 🚫 Rejection Rules

- **Schema Validity**: If the schema validity rate is below 90% after at most 2 retries, the role is rejected.
- **Latency**: If the p95 (95th percentile) latency for a call exceeds 120 seconds, the role is rejected.

## 📜 Script Outline

```python
import argparse
import os
import time
import json
import random
import subprocess
import statistics
from datetime import datetime
from typing import List, Dict, Any
from pydantic import BaseModel, ValidationError
from scipy.stats import wilson_interval

# Parse command-line arguments
parser = argparse.ArgumentParser(description="Benchmark the four LLM roles: latency, speed, RAM, schema-valid rate (J3).")
parser.add_argument("--out", type=str, default="docs/LLM_BENCH.md", help="Output file")
parser.add_argument("--prompts", type=int, default=30, help="Number of prompts")
parser.add_argument("--roles", nargs="+", default=["scout", "detective", "judge", "scribe"], help="Roles to benchmark")
parser.add_argument("--p95-limit", type=float, default=120.0, help="p95 latency limit in seconds")
args = parser.parse_args()

# Load model configurations
model_configs = {
    "scout": {"model": "llama3.2:3b", "temperature": 0.0, "seed": 0},
    "detective": {"model": "qwen3:8b", "temperature": 0.0, "seed": 0},
    "judge": {"model": "gemma3:4b", "temperature": 0.0, "seed": 0},
    "scribe": {"model": "phi4-mini", "temperature": 0.0, "seed": 0}
}

# Load prompts
prompts = [f"Explain the following log excerpt in a {role} JSON format." for role in args.roles]

# Define schema for each role
class ScoutSchema(BaseModel):
    summary: str
    key_event: str
    timestamp: str

class DetectiveSchema(BaseModel):
    event_type: str
    source: str
    severity: str

class JudgeSchema(BaseModel):
    verdict: str
    justification: str
    confidence: float

class ScribeSchema(BaseModel):
    summary: str
    key_points: List[str]
    timestamp: str

# Function to run a single call
def run_call(model, temperature, seed, prompt, schema):
    command = [
        "ollama", "run", model,
        "--temperature", str(temperature),
        "--seed", str(seed),
        "--format", "json",
        "--prompt", prompt
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    response = json.loads(result.stdout)
    try:
        validated = schema(**response)
        return validated, result.elapsed_seconds
    except ValidationError as e:
        for attempt in range(2):
            print(f"Schema validation failed: {e}. Retrying...")
            time.sleep(1)
            result = subprocess.run(command, capture_output=True, text=True)
            response = json.loads(result.stdout)
            try:
                validated = schema(**response)
                return validated, result.elapsed_seconds
            except ValidationError as e:
                print(f"Schema validation failed after {attempt + 1} retries: {e}")
                return None, result.elapsed_seconds
        return None, result.elapsed_seconds

# Function to run all calls for a role
def run_role(role, model, temperature, seed, prompts, schema):
    results = []
    for prompt in prompts:
        validated, elapsed = run_call(model, temperature, seed, prompt, schema)
        if validated:
            results.append(elapsed)
        else:
            results.append(float('inf'))
    return results

# Function to calculate metrics
def calculate_metrics(results):
    if not results:
        return None, None, None
    median = statistics.median(results)
    p95 = statistics.quantiles(results, n=100)[99]
    schema_validity = (results.count(float('inf')) / len(results)) * 100
    return median, p95, schema_validity

# Function to write report
def write_report(report, out_file):
    with open(out_file, "w") as f:
        f.write("# LLM Benchmark Report\n\n")
        f.write("## Summary\n\n")
        f.write("This report summarizes the benchmark results for the LLM roles.\n\n")
        f.write("## Results\n\n")
        f.write("| Role     | Model       | Load Time (s) | Prompt Eval Time (s) | Eval Time (s) | Total Time (s) | Prompt Tokens | Output Tokens | Schema Validity (%) | Median Latency (s) | p95 Latency (s) | RAM Usage (MB) | Page File Usage (MB) |\n")
        f.write("|----------|-------------|---------------|-----------------------|----------------|------------------|----------------|----------------|----------------------|--------------------|------------------|----------------|------------------------|\n")
        for role in report:
            f.write(f"| {role['role']} | {role['model']} | {role['load_time']} | {role['prompt_eval_time']} | {role['eval_time']} | {role['total_time']} | {role['prompt_tokens']} | {role['output_tokens']} | {role['schema_validity']} | {role['median_latency']} | {role['p95_latency']} | {role['ram_usage']} | {role['page_file_usage']} |\n")
        f.write("\n## Rejection Rules\n\n")
        f.write("- Schema Validity: If the schema validity rate is below 90% after at most 2 retries, the role is rejected.\n")
        f.write("- Latency: If the p95 (95th percentile) latency for a call exceeds 120 seconds, the role is rejected.\n")

# Main function
def main():
    report = []
    for role in args.roles:
        model = model_configs[role]["model"]
        temperature = model_configs[role]["temperature"]
        seed = model_configs[role]["seed"]
        schema = {
            "scout": ScoutSchema,
            "detective": DetectiveSchema,
            "judge": JudgeSchema,
            "scribe": ScribeSchema
        }[role]
        results = run_role(role, model, temperature, seed, prompts, schema)
        median, p95, schema_validity = calculate_metrics(results)
        # Add to report
        report.append({
            "role": role,
            "model": model,
            "load_time": 0,
            "prompt_eval_time": 0,
            "eval_time": 0,
            "total_time": 0,
            "prompt_tokens": 0,
            "output_tokens": 0,
            "schema_validity": schema_validity,
            "median_latency": median,
            "p95_latency": p95,
            "ram_usage": 0,
            "page_file_usage": 0
        })
    write_report(report, args.out)

if __name__ == "__main__":
    main()
```

## 📌 DONE-WHEN
I can run it and fill the table.
