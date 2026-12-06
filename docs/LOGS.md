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

## D0 — 50 hand-parsed HDFS lines (STUDENT, L0)

Do this before reading drain3's source and before D1. Fill the right column yourself; mark each
variable with `<*>`. Then group identical templates.

- Number of distinct templates in my 50 lines: ___
- Largest group (template, size): ___

Three reasons parsing is hard (in your own words):
1. ___
2. ___
3. ___

| # | Raw message (Content column, lines 1-50 of HDFS_2k) | Your template (use <*>) |
|---|------|------|
| 1 | `PacketResponder 1 for block blk_38865049064139660 terminating` | |
| 2 | `PacketResponder 0 for block blk_-6952295868487656571 terminating` | |
| 3 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.73.220:50010 is added to blk_7128370237687728475 size 67108864` | |
| 4 | `PacketResponder 2 for block blk_8229193803249955061 terminating` | |
| 5 | `PacketResponder 2 for block blk_-6670958622368987959 terminating` | |
| 6 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.43.115:50010 is added to blk_3050920587428079149 size 67108864` | |
| 7 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.203.80:50010 is added to blk_7888946331804732825 size 67108864` | |
| 8 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.11.85:50010 is added to blk_2377150260128098806 size 67108864` | |
| 9 | `PacketResponder 2 for block blk_572492839287299681 terminating` | |
| 10 | `Received block blk_3587508140051953248 of size 67108864 from /10.251.42.84` | |
| 11 | `Received block blk_5402003568334525940 of size 67108864 from /10.251.214.112` | |
| 12 | `Receiving block blk_5792489080791696128 src: /10.251.30.6:33145 dest: /10.251.30.6:50010` | |
| 13 | `Receiving block blk_1724757848743533110 src: /10.251.111.130:49851 dest: /10.251.111.130:50010` | |
| 14 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.110.8:50010 is added to blk_8015913224713045110 size 67108864` | |
| 15 | `Receiving block blk_-5623176793330377570 src: /10.251.75.228:53725 dest: /10.251.75.228:50010` | |
| 16 | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000590_0/part-00590. blk_-1727475099218615100` | |
| 17 | `PacketResponder 1 for block blk_5017373558217225674 terminating` | |
| 18 | `Received block blk_9212264480425680329 of size 67108864 from /10.251.123.1` | |
| 19 | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000742_0/part-00742. blk_-7878121102358435702` | |
| 20 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.111.130:50010 is added to blk_4568434182693165548 size 67108864` | |
| 21 | `Received block blk_-5704899712662113150 of size 67108864 from /10.251.91.229` | |
| 22 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.74.79:50010 is added to blk_-4794867979917102672 size 67108864` | |
| 23 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.38.197:50010 is added to blk_8763662564934652249 size 67108864` | |
| 24 | `Received block blk_-5861636720645142679 of size 67108864 from /10.251.70.211` | |
| 25 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.74.134:50010 is added to blk_7453815855294711849 size 67108864` | |
| 26 | `Receiving block blk_-28342503914935090 src: /10.251.123.132:57542 dest: /10.251.123.132:50010` | |
| 27 | `Received block blk_8291449241650212794 of size 67108864 from /10.251.89.155` | |
| 28 | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000487_0/part-00487. blk_-5319073033164653435` | |
| 29 | `Verification succeeded for blk_-4980916519894289629` | |
| 30 | `Received block blk_-5974833545991408899 of size 67108864 from /10.251.31.180` | |
| 31 | `Receiving block blk_-5009020203888190378 src: /10.251.199.19:52622 dest: /10.251.199.19:50010` | |
| 32 | `Received block blk_6921674711959888070 of size 67108864 from /10.251.65.203` | |
| 33 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.7.244:50010 is added to blk_5165786360127153975 size 67108864` | |
| 34 | `Receiving block blk_2937758977269298350 src: /10.251.194.129:37476 dest: /10.251.194.129:50010` | |
| 35 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.6.191:50010 is added to blk_673825774073966710 size 67108864` | |
| 36 | `Received block blk_-7526945448667194862 of size 67108864 from /10.251.203.80` | |
| 37 | `Received block blk_-2094397855762091248 of size 67108864 from /10.251.126.83` | |
| 38 | `Received block blk_-8523968015014407246 of size 67108864 from /10.251.214.225` | |
| 39 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.89.155:50010 is added to blk_8181993091797661153 size 67108864` | |
| 40 | `Receiving block blk_-6276023454199613372 src: /10.251.65.237:34085 dest: /10.251.65.237:50010` | |
| 41 | `Received block blk_4755566011267050000 of size 67108864 from /10.251.75.79` | |
| 42 | `Received block blk_-3909548841543565741 of size 3542967 from /10.251.195.33` | |
| 43 | `Receiving block blk_-6809181994368905854 src: /10.250.17.225:51754 dest: /10.250.17.225:50010` | |
| 44 | `Received block blk_8829027411458566099 of size 67108864 from /10.251.38.214` | |
| 45 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.106.50:50010 is added to blk_-29548654251973735 size 67108864` | |
| 46 | `PacketResponder 1 for block blk_-5073870177832699716 terminating` | |
| 47 | `Received block blk_-8241093737585222406 of size 67108864 from /10.250.5.161` | |
| 48 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.111.228:50010 is added to blk_-2480595760294717232 size 67108864` | |
| 49 | `PacketResponder 0 for block blk_7791237942696729620 terminating` | |
| 50 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.202.134:50010 is added to blk_2113880130496815041 size 3549917` | |

## D1 — my SimpleDrain (STUDENT, L0)

`app/ml/simple_drain.py` (interface stub provided; algorithm written by me). Tests:
`pytest -q tests/test_parser.py` (18 tests covering 20 cases; they skip until `IMPLEMENTED = True`).

- Depth / threshold chosen: ___ / ___
- What happens when the threshold is too high: ___
- What happens when the threshold is too low: ___
- Throughput: `python ml/training/eval_parser.py --dataset HDFS --parser own --throughput 100000`
  → ___ lines/s (drain3 on the same 100,000 lines: 22,956 lines/s).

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
| HDFS | own | ___ | ___ / 14 | ___ |
| BGL | drain3 (sim_th 0.4, depth 4) | **0.9685** | 105 / 120 | 30,022 |
| BGL | own | ___ | ___ / 120 | ___ |

Sanity check: the LogHub benchmark (Zhu et al., ICSE-SEIP 2019) reports Drain at about 0.998 on
HDFS and 0.963 on BGL, close to our 0.9975 and 0.9685, so harness and metric behave as expected.

### drain3 error analysis (reference; written by Claude from `--errors 10` output)

| # | Dataset | Kind | Example message (shortened) | Cause in one sentence |
|---|------|------|------|------|
| 1 | HDFS | split | `BLOCK* ask 10.250.18.114:50010 to delete  blk_…` (1 to 9 block IDs) | Drain routes by token count first, so the same event with a variable-length list of block IDs lands in different length branches. |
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

### Error analysis of MY parser (STUDENT): 10 wrong messages, one sentence each
1. ___

### Limits of this evaluation
- 2,000 lines per dataset: the HDFS 2k sample has only 14 templates; the full 11.2M-line log has
  rarer templates and new ones over time. Accuracy here is an optimistic upper bound.
- The LogHub 2k samples were used by many parser papers to tune settings; tuning our threshold on
  the same 2k lines and reporting on them overstates accuracy. Tune on HDFS, check on BGL (or a
  different 2k slice) before claiming.
- Grouping accuracy ignores template *text* quality (e.g. whether `blk_<*>` is extracted well).
- After your own evaluation only: read drain3's source for one hour and write what you would
  change in yours: ___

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
  asserts identical template IDs (passes for drain3; runs for `own` once D1 is implemented).
