SCOUT (llama3.2:3b) on **dev** (20 bundles, tag `smoke`): macro-F1 **0.315**, accuracy 0.300, schema-valid after <= 2 retries 100.0% [95% Wilson 83.9%, 100.0%] (first attempt 100.0%), latency median 12.0 s / p95 40.7 s. Prompt version `75fae54b97039098`.

| Class | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| application_error | 8 | 0.40 | 0.25 | 0.31 |
| configuration | 3 | 0.00 | 0.00 | 0.00 |
| network | 6 | 1.00 | 0.17 | 0.29 |
| unknown | 3 | 0.50 | 1.00 | 0.67 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | security_suspected | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| application_error | 2 | 0 | 0 | 0 | 0 | 3 | 3 |
| configuration | 0 | 0 | 3 | 0 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 3 | 0 | 0 | 1 | 2 | 0 | 0 |
| security_suspected | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| storage | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| unknown | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
