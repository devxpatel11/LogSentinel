SCOUT (llama3.2:3b) on **dev** (111 bundles, tag `v1`): macro-F1 **0.521**, accuracy 0.495, schema-valid after <= 2 retries 100.0% [95% Wilson 96.7%, 100.0%] (first attempt 100.0%), latency median 11.2 s / p95 37.1 s. Prompt version `75fae54b97039098`. (95% bootstrap CI macro-F1 [0.383, 0.642], accuracy [0.405, 0.586])

| Class | Support | Precision | Recall [95% Wilson] | F1 |
|---|---:|---:|---:|---:|
| application_error | 25 | 0.59 | 0.52 [0.33, 0.70] | 0.55 |
| configuration | 4 | 1.00 | 0.25 [0.05, 0.70] | 0.40 |
| network | 39 | 0.64 | 0.23 [0.13, 0.38] | 0.34 |
| storage | 16 | 0.62 | 1.00 [0.81, 1.00] | 0.76 |
| unknown | 27 | 0.52 | 0.59 [0.41, 0.75] | 0.55 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | security_suspected | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| application_error | 13 | 0 | 1 | 0 | 1 | 3 | 7 |
| configuration | 0 | 1 | 3 | 0 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 8 | 0 | 3 | 9 | 9 | 2 | 8 |
| security_suspected | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| storage | 0 | 0 | 0 | 0 | 0 | 16 | 0 |
| unknown | 1 | 0 | 0 | 5 | 0 | 5 | 16 |
