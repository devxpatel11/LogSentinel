SCOUT (llama3.2:3b) on **dev** (111 bundles, tag `dev`): macro-F1 **0.698**, accuracy 0.667, schema-valid after <= 2 retries 100.0% [95% Wilson 96.7%, 100.0%] (first attempt 100.0%), latency median 8.4 s / p95 21.5 s. Prompt version `8e86a3b6ff113f72`. (95% bootstrap CI macro-F1 [0.539, 0.801], accuracy [0.577, 0.748])

| Class | Support | Precision | Recall [95% Wilson] | F1 |
|---|---:|---:|---:|---:|
| application_error | 25 | 0.86 | 0.72 [0.52, 0.86] | 0.78 |
| configuration | 4 | 1.00 | 0.50 [0.15, 0.85] | 0.67 |
| network | 39 | 0.81 | 0.54 [0.39, 0.68] | 0.65 |
| storage | 16 | 0.70 | 1.00 [0.81, 1.00] | 0.82 |
| unknown | 27 | 0.53 | 0.63 [0.44, 0.78] | 0.58 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | application_error | configuration | dependency_failure | network | storage | unknown |
|---|---:|---:|---:|---:|---:|---:|
| application_error | 18 | 0 | 0 | 0 | 0 | 7 |
| configuration | 2 | 2 | 0 | 0 | 0 | 0 |
| dependency_failure | 0 | 0 | 0 | 0 | 0 | 0 |
| network | 1 | 0 | 7 | 21 | 2 | 8 |
| storage | 0 | 0 | 0 | 0 | 16 | 0 |
| unknown | 0 | 0 | 0 | 5 | 5 | 17 |
