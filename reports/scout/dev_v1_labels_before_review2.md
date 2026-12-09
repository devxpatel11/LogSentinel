SCOUT (llama3.2:3b) on **dev** (111 bundles, tag `v1`): macro-F1 **0.441**, accuracy 0.486, schema-valid after <= 2 retries 100.0% [95% Wilson 96.7%, 100.0%] (first attempt 100.0%), latency median 11.2 s / p95 37.1 s.

| Class | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| application_error | 25 | 0.59 | 0.52 | 0.55 |
| network | 39 | 0.64 | 0.23 | 0.34 |
| resource_exhaustion | 4 | 0.00 | 0.00 | 0.00 |
| storage | 16 | 0.62 | 1.00 | 0.76 |
| unknown | 27 | 0.52 | 0.59 | 0.55 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | resource_exhaustion | security_suspected | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| application_error | 13 | 0 | 1 | 0 | 0 | 1 | 3 | 7 |
| configuration | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 8 | 0 | 3 | 9 | 0 | 9 | 2 | 8 |
| resource_exhaustion | 0 | 1 | 3 | 0 | 0 | 0 | 0 | 0 |
| security_suspected | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| storage | 0 | 0 | 0 | 0 | 0 | 0 | 16 | 0 |
| unknown | 1 | 0 | 0 | 5 | 0 | 0 | 5 | 16 |
