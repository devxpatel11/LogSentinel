SCOUT (llama3.2:3b) on **dev** (111 bundles, tag `v3`): macro-F1 **0.691**, accuracy 0.658, schema-valid after <= 2 retries 100.0% [95% Wilson 96.7%, 100.0%] (first attempt 100.0%), latency median 9.2 s / p95 29.7 s. Prompt version `38c34852ba33e239`. (95% bootstrap CI macro-F1 [0.528, 0.791], accuracy [0.568, 0.739])

| Class | Support | Precision | Recall [95% Wilson] | F1 |
|---|---:|---:|---:|---:|
| application_error | 25 | 0.83 | 0.60 [0.41, 0.77] | 0.70 |
| configuration | 4 | 1.00 | 0.50 [0.15, 0.85] | 0.67 |
| network | 39 | 0.81 | 0.56 [0.41, 0.71] | 0.67 |
| storage | 16 | 0.73 | 1.00 [0.81, 1.00] | 0.84 |
| unknown | 27 | 0.51 | 0.67 [0.48, 0.81] | 0.58 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | resource_exhaustion | security_suspected | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| application_error | 15 | 0 | 0 | 0 | 0 | 1 | 0 | 9 |
| configuration | 0 | 2 | 0 | 0 | 2 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 3 | 0 | 1 | 22 | 0 | 3 | 2 | 8 |
| resource_exhaustion | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| security_suspected | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| storage | 0 | 0 | 0 | 0 | 0 | 0 | 16 | 0 |
| unknown | 0 | 0 | 0 | 5 | 0 | 0 | 4 | 18 |
