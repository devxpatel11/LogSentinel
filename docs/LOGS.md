# Log parsing (Week 3: D0–D3)

## What a log template is

A log line = constant text written by a fixed `log.info(...)` statement + variable fields filled
in at run time. Parsing separates them:

```
raw:       PacketResponder 1 for block blk_38865049064139660 terminating
template:  PacketResponder <*> for block blk_<*> terminating
params:    ["1", "38865049064139660"]
```

Downstream (Week 4+) each line becomes a *template ID*: a small symbol alphabet that sessions,
counts and sequence models (LSTM) can use. Millions of distinct strings become ~50 event types.

## D0 — 50 hand-parsed HDFS lines

Hand-parsed before looking at drain3's source (owner later delegated L0 tasks to Claude Code,
see STATE.md Decisions, 2026-12-06). Each variable is marked `<*>`; `50010` is kept as a
constant because it is the fixed DataNode transfer port in every line of this sample.
Checked afterwards against the LogHub `EventId` column: grouping accuracy of the hand templates
on these 50 lines = 1.0 (same 6 groups as the ground truth).

- Number of distinct templates in the 50 lines: **6**
- Largest group: a tie at **15 lines** each: `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` and `Received block blk_<*> of size <*> from /<*>` (then `PacketResponder …` 8, `Receiving block …` 8, `allocateBlock` 3, `Verification succeeded` 1)
- Text differences from LogHub's templates (grouping identical): LogHub writes `<*>:<*>` where I kept the constant port `50010`, and collapses the whole `/user/root/rand/_temporary/...` path into `/<*>`. Both are valid choices; a template is a modelling decision, not a fact.

Three reasons parsing is hard:
1. **Constant or variable is not visible in a single line.** `50010` looks like a number but never
   changes here; `y+`/`z+` in BGL look like variables but the ground truth treats them as constants.
   Only many lines reveal which tokens vary, so a parser must decide online with partial evidence.
2. **Variable-length fields.** One event can print a list of block IDs (`BLOCK* ask … to delete
   blk_… blk_…`; 1, 9 or 100 IDs in the labelled 2k sample, although all 5,545 such lines in the
   full HDFS_v1 log carry exactly one), so the token count, which Drain uses as its first routing key, changes
   for the same template; dotted tokens (`depth.....0`) also glue a constant and a value together.
3. **Logs change over time and are noisy.** New software versions add or reword templates, lines can
   be truncated or interleaved, and the parser must assign stable IDs online, in one pass, without
   ever seeing the full dataset; early merges cannot be undone.

| # | Raw message (Content column, lines 1-50 of HDFS_2k) | Your template (use <*>) |
|---|------|------|
| 1 | `PacketResponder 1 for block blk_38865049064139660 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 2 | `PacketResponder 0 for block blk_-6952295868487656571 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 3 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.73.220:50010 is added to blk_7128370237687728475 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 4 | `PacketResponder 2 for block blk_8229193803249955061 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 5 | `PacketResponder 2 for block blk_-6670958622368987959 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 6 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.43.115:50010 is added to blk_3050920587428079149 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 7 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.203.80:50010 is added to blk_7888946331804732825 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 8 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.11.85:50010 is added to blk_2377150260128098806 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 9 | `PacketResponder 2 for block blk_572492839287299681 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 10 | `Received block blk_3587508140051953248 of size 67108864 from /10.251.42.84` | `Received block blk_<*> of size <*> from /<*>` |
| 11 | `Received block blk_5402003568334525940 of size 67108864 from /10.251.214.112` | `Received block blk_<*> of size <*> from /<*>` |
| 12 | `Receiving block blk_5792489080791696128 src: /10.251.30.6:33145 dest: /10.251.30.6:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 13 | `Receiving block blk_1724757848743533110 src: /10.251.111.130:49851 dest: /10.251.111.130:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 14 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.110.8:50010 is added to blk_8015913224713045110 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 15 | `Receiving block blk_-5623176793330377570 src: /10.251.75.228:53725 dest: /10.251.75.228:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 16 | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000590_0/part-00590. blk_-1727475099218615100` | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_<*>_<*>_m_<*>_<*>/part-<*>. blk_<*>` |
| 17 | `PacketResponder 1 for block blk_5017373558217225674 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 18 | `Received block blk_9212264480425680329 of size 67108864 from /10.251.123.1` | `Received block blk_<*> of size <*> from /<*>` |
| 19 | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000742_0/part-00742. blk_-7878121102358435702` | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_<*>_<*>_m_<*>_<*>/part-<*>. blk_<*>` |
| 20 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.111.130:50010 is added to blk_4568434182693165548 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 21 | `Received block blk_-5704899712662113150 of size 67108864 from /10.251.91.229` | `Received block blk_<*> of size <*> from /<*>` |
| 22 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.74.79:50010 is added to blk_-4794867979917102672 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 23 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.38.197:50010 is added to blk_8763662564934652249 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 24 | `Received block blk_-5861636720645142679 of size 67108864 from /10.251.70.211` | `Received block blk_<*> of size <*> from /<*>` |
| 25 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.74.134:50010 is added to blk_7453815855294711849 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 26 | `Receiving block blk_-28342503914935090 src: /10.251.123.132:57542 dest: /10.251.123.132:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 27 | `Received block blk_8291449241650212794 of size 67108864 from /10.251.89.155` | `Received block blk_<*> of size <*> from /<*>` |
| 28 | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000487_0/part-00487. blk_-5319073033164653435` | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_<*>_<*>_m_<*>_<*>/part-<*>. blk_<*>` |
| 29 | `Verification succeeded for blk_-4980916519894289629` | `Verification succeeded for blk_<*>` |
| 30 | `Received block blk_-5974833545991408899 of size 67108864 from /10.251.31.180` | `Received block blk_<*> of size <*> from /<*>` |
| 31 | `Receiving block blk_-5009020203888190378 src: /10.251.199.19:52622 dest: /10.251.199.19:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 32 | `Received block blk_6921674711959888070 of size 67108864 from /10.251.65.203` | `Received block blk_<*> of size <*> from /<*>` |
| 33 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.7.244:50010 is added to blk_5165786360127153975 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 34 | `Receiving block blk_2937758977269298350 src: /10.251.194.129:37476 dest: /10.251.194.129:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 35 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.6.191:50010 is added to blk_673825774073966710 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 36 | `Received block blk_-7526945448667194862 of size 67108864 from /10.251.203.80` | `Received block blk_<*> of size <*> from /<*>` |
| 37 | `Received block blk_-2094397855762091248 of size 67108864 from /10.251.126.83` | `Received block blk_<*> of size <*> from /<*>` |
| 38 | `Received block blk_-8523968015014407246 of size 67108864 from /10.251.214.225` | `Received block blk_<*> of size <*> from /<*>` |
| 39 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.89.155:50010 is added to blk_8181993091797661153 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 40 | `Receiving block blk_-6276023454199613372 src: /10.251.65.237:34085 dest: /10.251.65.237:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 41 | `Received block blk_4755566011267050000 of size 67108864 from /10.251.75.79` | `Received block blk_<*> of size <*> from /<*>` |
| 42 | `Received block blk_-3909548841543565741 of size 3542967 from /10.251.195.33` | `Received block blk_<*> of size <*> from /<*>` |
| 43 | `Receiving block blk_-6809181994368905854 src: /10.250.17.225:51754 dest: /10.250.17.225:50010` | `Receiving block blk_<*> src: /<*>:<*> dest: /<*>:50010` |
| 44 | `Received block blk_8829027411458566099 of size 67108864 from /10.251.38.214` | `Received block blk_<*> of size <*> from /<*>` |
| 45 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.106.50:50010 is added to blk_-29548654251973735 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 46 | `PacketResponder 1 for block blk_-5073870177832699716 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 47 | `Received block blk_-8241093737585222406 of size 67108864 from /10.250.5.161` | `Received block blk_<*> of size <*> from /<*>` |
| 48 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.111.228:50010 is added to blk_-2480595760294717232 size 67108864` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |
| 49 | `PacketResponder 0 for block blk_7791237942696729620 terminating` | `PacketResponder <*> for block blk_<*> terminating` |
| 50 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.202.134:50010 is added to blk_2113880130496815041 size 3549917` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <*>:50010 is added to blk_<*> size <*>` |

## D1 — SimpleDrain

`app/ml/simple_drain.py`: mask (shared `app/ml/masking.py`) → whitespace tokenise → route by token
count → route by the first (depth − 3) tokens (a token with a digit goes to the `<*>` child; a full
node overflows to `<*>`) → at the leaf pick the template with the highest share of equal tokens
(ties: more `<*>`) → merge if ≥ threshold, else new cluster. `match()` is read-only; `save`/`load`
write the settings, clusters and tree as JSON. Tests: `pytest -q tests/test_parser.py` (18 tests,
20 cases) and the Postgres restart test in `tests/test_parser_interface.py` all pass.

Depth convention: depth counts root, length layer, token layers and the leaf layer, as in the Drain
paper and drain3. A first version used depth − 2 token layers; its depth 3 reproduced drain3's
depth 4 exactly, which exposed the off-by-one, so it was aligned with the paper.

- Depth / threshold chosen: **4 / 0.5** (grid over depth 3–5 × threshold 0.3–0.9 on both 2k samples)

| Threshold | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 |
|---|---|---|---|---|---|---|---|
| HDFS accuracy / clusters (depth 4) | 0.9975 / 16 | 0.9975 / 16 | 0.9975 / 16 | 0.9975 / 16 | 0.9975 / 16 | 0.9400 / 128 | 0.8085 / 192 |
| BGL accuracy / clusters (depth 4) | 0.9310 / 100 | 0.9685 / 105 | 0.9685 / 105 | 0.5155 / 870 | 0.5200 / 874 | 0.5175 / 985 | 0.4895 / 1,034 |

BGL by depth at threshold 0.5: depth 3 = 0.9455 (102 clusters), depth 4 = 0.9685, depth 5 = 0.8670
(108): one prefix token is enough; a second prefix level splits events whose second token varies.

- **Threshold too high** (≥ 0.6 on BGL, ≥ 0.8 on HDFS): over-splitting. Short messages can never reach
  it (a 2-token line such as `generating core.1234` has at most 1/2 = 0.5 equal tokens), so every
  variant becomes its own cluster: BGL jumps from 105 to ~870 clusters and accuracy halves.
- **Threshold too low** (0.3): over-merging. Different events that share a few words merge into one
  general template (BGL 100 clusters for 120 true templates, accuracy 0.93).
- Throughput, 100,000 raw lines, back-to-back on the same machine (2026-12-06,
  `--throughput 100000`): HDFS own **57,919** vs drain3 47,538 lines/s; BGL own **40,648** vs drain3
  37,518 lines/s. (An earlier drain3 run measured 23,774 lines/s under heavier machine load: compare
  only numbers measured back-to-back.)

## D2 — grouping accuracy on the LogHub 2k samples

Metric (`app/ml/parse_eval.py`): a message is correct only if the set of messages in its
predicted cluster equals the set of messages with its ground-truth template; accuracy = share of
correct messages. Validated on a hand-computed 6-message toy example (= 1/3) plus edge cases in
`tests/test_parser_eval.py` (all-in-one cluster = 0, every line alone = 0, empty input rejected).

Command: `python ml/training/eval_parser.py --dataset HDFS|BGL --parser own|drain3 [--errors 10]`
(results also in `reports/parsing/*.json`). Measured 2026-12-06, same masking for both parsers
(`app/ml/masking.py`: IP, block ID, hex, number).

| Dataset (2,000 lines) | Parser | Grouping accuracy | Templates found / true | Lines/s (2k sample) |
|------|------|------|------|------|
| HDFS | drain3 (sim_th 0.4, depth 4) | **0.9975** | 16 / 14 | 21,265 |
| HDFS | own (threshold 0.5, depth 4) | **0.9975** | 16 / 14 | 65,766 |
| BGL | drain3 (sim_th 0.4, depth 4) | **0.9685** | 105 / 120 | 30,022 |
| BGL | own (threshold 0.5, depth 4) | **0.9685** | 105 / 120 | 53,353 |

Sanity check: the LogHub benchmark (Zhu et al., ICSE-SEIP 2019) reports Drain at about 0.998 on
HDFS and 0.963 on BGL, close to our 0.9975 and 0.9685, so harness and metric behave as expected.

### drain3 error analysis (reference; written by Claude from `--errors 10` output)

| # | Dataset | Kind | Example message (shortened) | Cause in one sentence |
|---|------|------|------|------|
| 1 | HDFS | split | `BLOCK* ask 10.250.18.114:50010 to delete  blk_…` (1, 9 or 100 block IDs in the 2k sample) | Drain routes by token count first, so the same event with a variable-length list of block IDs lands in different length branches. |
| 2 | BGL | merged | `program interrupt: illegal instruction......0` | Five true templates (`illegal instruction`, `imprecise exception`, `privileged instruction`, …) share most tokens, so similarity ≥ 0.4 merges them. |
| 3 | BGL | merged | `data store interrupt caused by dcbf.........0` | `dcbf…0` vs `icbi…0` (E53, E54) differ in one dotted token, which Drain wildcards. |
| 4 | BGL | merged | `guaranteed instruction cache block touch.0` | Ground truth separates variants that differ in one constant word; Drain treats that word as a variable. |
| 5 | BGL | merged | `icache prefetch depth....................0` | `depth....0` and `threshold....0` are each one token (dots, no space), so Drain turns the whole token into `<*>` and merges two true templates (E71, E72). |
| 6 | BGL | merged | `ciod: Error creating node map from file /p/gb2/…map: No child processes` | The file path and error suffix vary; three true templates end up in one cluster. |
| 7 | BGL | merged | `1 torus receiver z+ input pipe error(s) (dcr 0x02f0) detected and corrected` | Axis tokens (`x+`, `z+`) are constants in the truth but look like variables to Drain. |
| 8 | BGL | merged | `ciod: duplicate canonical-rank 31 to logical-rank 0 mapping … file /p/gb2/…` | Shares its long tail `… at line <*> of node map file /<*>` and token count with a different event (E42, `Z coordinate … exceeds physical dimension`), so similarity passes 0.4. |
| 9 | BGL | merged | `critical input interrupt (unit=0x0b bit=0x06): warning for torus y+ wire` | E44 and E45 differ only in the wire name (`y+` vs `z-`), one token out of ~10, so Drain wildcards it and merges them. |
| 10 | BGL | merged | `ciod: Error reading message prefix on CioStream socket to 172.16.96.116:52839, …` | Several reasons (`Connection reset by peer`, `Link has been severed`) share the prefix and merge. |

Cheap fixes to try in your parser: split on `=` and `:` in addition to spaces (extra delimiters),
mask `0x…` inside `key=value`, and a slightly higher threshold for short messages.

Own parser = drain3 on both samples, and `--errors 10` lists the same messages. That is expected: same
masks, same routing (length + first token), same similarity rule, and on these samples no leaf had
competing clusters near the threshold, so both make the same online merge decisions.

### Error analysis of the own parser: 10 wrong messages, one sentence each
1. HDFS, split, `BLOCK* ask 10.250.18.114:50010 to delete  blk_…`: the number of block IDs varies (1, 9 or 100 in the 2k sample; always 1 in the full HDFS_v1 log), so the length layer puts one event in several branches.
2. BGL, merged, `program interrupt: illegal instruction......0`: dotted tokens glue the constant reason to the value, so `instruction......0` vs `exception.......0` becomes `<*>` and five true events merge.
3. BGL, merged, `data store interrupt caused by dcbf.........0`: `dcbf` vs `icbi` sit inside one dotted token, which is wildcarded.
4. BGL, merged, `guaranteed instruction cache block touch.0`: the variant word and value form one token, so `touch.0` and `<other>.0` merge.
5. BGL, merged, `icache prefetch depth....................0`: `depth…0` and `threshold…0` are one token each; wildcarding it merges E71 and E72.
6. BGL, merged, `ciod: Error creating node map from file …: No child processes`: the path and the error reason have equal token counts across three events, and 3 differing tokens out of ~12 still pass 0.5.
7. BGL, merged, `1 torus receiver z+ input pipe error(s) (dcr 0x02f0) …`: the axis token (`x+`, `y+`, `z+`) is a constant in the truth but one differing token out of 11 is merged.
8. BGL, merged, `ciod: duplicate canonical-rank 31 to logical-rank 0 mapping …`: shares its length and long tail with E42, so similarity passes 0.5.
9. BGL, merged, `critical input interrupt (unit=0x0b bit=0x06): warning for torus y+ wire`: the hex values are masked (`unit=<HEX> bit=<HEX>`), so E44 and E45 differ only in the wire token (`y+` vs `z-`), 1 of 10 tokens, and merge.
10. BGL, merged, `ciod: Error reading message prefix on CioStream socket to 172.16.96.116:52839, …`: the different reasons at the end (`Connection reset by peer`, `Link has been severed`) are a minority of tokens.

Fixes worth trying (not applied, to keep the comparison with drain3 fair): split on runs of `.` (and on `=`, `:`)
as extra delimiters; a per-length threshold (stricter for long, shared-prefix messages).

### Limits of this evaluation
- 2,000 lines per dataset: the HDFS 2k sample has only 14 templates; the full 11.2M-line log has
  rarer templates and new ones over time. Accuracy here is an optimistic upper bound.
- The LogHub 2k samples were used by many parser papers to tune settings; tuning our threshold on
  the same 2k lines and reporting on them overstates accuracy. Tune on HDFS, check on BGL (or a
  different 2k slice) before claiming.
- Grouping accuracy ignores template *text* quality (e.g. whether `blk_<*>` is extracted well).
- After the own evaluation, drain3's source (`drain3/drain.py`) was read. What it does that SimpleDrain
  does not, and whether to adopt it: (1) `extra_delimiters` (adopt: should fix errors 2–5);
  (2) a bounded LRU cache of clusters (`max_clusters`) for memory safety on endless streams (adopt
  before Week 15 load tests); (3) `parametrize_numeric_tokens` and the "full search" match strategy
  that re-checks all clusters of a length when the tree path misses (useful for `match` on unseen
  prefixes); (4) its depth also counts the leaf layer, which our first version did not.

## D3 — parser interface and persistence

- `app/ml/parser.py`: `LogParser.parse(line) -> ParsedLine(template_id, template, params)`, two
  implementations: `Drain3Parser` (wraps drain3) and `OwnParser` (wraps the student's
  `SimpleDrain` without touching its internals). `get_parser(settings.parser)` chooses by the
  `PARSER=own|drain3` setting (default `drain3` until D1 exists).
- Persistence (`app/db/template_store.py`): table `templates(id, parser, cluster_id, text,
  first_seen, updated_at)` with unique `(parser, cluster_id)`; the template row is updated in
  place when a cluster generalises, so `template_id` is stable. `parser_state(parser, state)`
  holds the latest snapshot of the parser's tree, written by `checkpoint()`.
- Test: `tests/test_parser_interface.py::test_restart_and_reparse_same_template_ids_postgres`
  parses 1,000 lines, checkpoints, builds a new parser object from Postgres, re-parses, and
  asserts identical template IDs (passes for both drain3 and own).
