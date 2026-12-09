# Labelling agreement (K3)

Second labeller: **qwen3:8b** (local LLM, not the SCOUT model; temperature 0) given only docs/LABELLING_GUIDE.md sections 1-5. A classmate was not available (solo project); an LLM second labeller is weaker evidence than a person and is disclosed as such.

Sample: 30 bundles, stratified by silver label, both splits. Raw agreement **76.7%**, Cohen's kappa **0.708** (sklearn `cohen_kappa_score`; 1 = perfect, 0 = chance level).

Disagreements (7):

| Incident | Source | Silver label | Second labeller |
|---|---|---|---|
| inc-2098b2bac4bb | BGL | network | unknown |
| inc-0e3009ef815e | HDFS | unknown | storage |
| inc-c9e4d8fd6294 | BGL | unknown | application_error |
| inc-8de479b4b313 | BGL | unknown | application_error |
| inc-aedefde41067 | BGL | network | application_error |
| inc-c96df8411c55 | BGL | unknown | application_error |
| inc-e3add8279b3e | BGL | unknown | application_error |
