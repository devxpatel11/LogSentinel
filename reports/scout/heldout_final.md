SCOUT (llama3.2:3b) on **heldout** (109 bundles, tag `v2`): macro-F1 **0.650**, accuracy 0.578, schema-valid after <= 2 retries 100.0% [95% Wilson 96.6%, 100.0%] (first attempt 100.0%), latency median 8.2 s / p95 22.1 s. Prompt version `8e86a3b6ff113f72`. (95% bootstrap CI macro-F1 [0.461, 0.743], accuracy [0.477, 0.670])

| Class | Support | Precision | Recall [95% Wilson] | F1 |
|---|---:|---:|---:|---:|
| application_error | 24 | 0.67 | 0.58 [0.39, 0.76] | 0.62 |
| configuration | 3 | 1.00 | 0.67 [0.21, 0.94] | 0.80 |
| network | 39 | 0.72 | 0.54 [0.39, 0.68] | 0.62 |
| storage | 16 | 0.71 | 0.94 [0.72, 0.99] | 0.81 |
| unknown | 27 | 0.39 | 0.41 [0.25, 0.59] | 0.40 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | security_suspected | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| application_error | 14 | 0 | 0 | 0 | 0 | 0 | 10 |
| configuration | 1 | 2 | 0 | 0 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 2 | 0 | 7 | 21 | 0 | 2 | 7 |
| security_suspected | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| storage | 1 | 0 | 0 | 0 | 0 | 15 | 0 |
| unknown | 3 | 0 | 0 | 8 | 1 | 4 | 11 |
