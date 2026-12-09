# SCOUT few-shot examples (K2)

Three evidence bundles from the **dev** split of the triage benchmark (never held-out), with the
answer a careful labeller gives. They are sent before the real bundle as user / assistant turns
(`app/llm/scout.py`, `examples()`), and `scripts/eval_scout.py` leaves them out of the dev score.

| File | Teaches |
|---|---|
| `01_hdfs_network.json` | a block-transfer failure (`Could not read from stream`) is `network`; cite the error line, not the routine ones |
| `02_hdfs_storage.json` | nine lines, eight of them routine: the one warning (`BlockInfo not found in volumeMap`) decides `storage` |
| `03_bgl_hardware_unknown.json` | a hardware machine check has no taxonomy class: `unknown` with `needs_analysis = true` |

The log lines are short quotations from LogHub (HDFS_v1, BGL), used for research and learning as
the LogHub terms allow; cite: Zhu et al., "Loghub: A Large Collection of System Log Datasets for
AI-driven Log Analytics", ISSRE 2023, https://github.com/logpai/loghub (docs/DATA.md).
