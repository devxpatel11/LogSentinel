SCOUT (llama3.2:3b) on **dev** (111 bundles, tag `v2`): macro-F1 **0.700**, accuracy 0.667, schema-valid after <= 2 retries 100.0% [95% Wilson 96.7%, 100.0%] (first attempt 100.0%), latency median 12.4 s / p95 34.7 s. Prompt version `8e86a3b6ff113f72`. (95% bootstrap CI macro-F1 [0.541, 0.802], accuracy [0.577, 0.748])

| Class | Support | Precision | Recall [95% Wilson] | F1 |
|---|---:|---:|---:|---:|
| application_error | 25 | 0.86 | 0.72 [0.52, 0.86] | 0.78 |
| configuration | 4 | 1.00 | 0.50 [0.15, 0.85] | 0.67 |
| network | 39 | 0.81 | 0.54 [0.39, 0.68] | 0.65 |
| storage | 16 | 0.70 | 1.00 [0.81, 1.00] | 0.82 |
| unknown | 27 | 0.55 | 0.63 [0.44, 0.78] | 0.59 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | security_suspected | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| application_error | 18 | 0 | 0 | 0 | 1 | 0 | 6 |
| configuration | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 1 | 0 | 7 | 21 | 0 | 2 | 8 |
| security_suspected | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| storage | 0 | 0 | 0 | 0 | 0 | 16 | 0 |
| unknown | 0 | 0 | 0 | 5 | 0 | 5 | 17 |
