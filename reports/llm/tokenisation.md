| # | Group | Chars | qwen3 | phi4-mini | llama3.2:3b | gemma3:4b |
|---:|---|---:|---:|---:|---:|---:|
| 1 | HDFS | 142 | 94 | 53 | 54 | 96 |
| 2 | HDFS | 117 | 53 | 31 | 31 | 56 |
| 3 | HDFS | 124 | 85 | 47 | 48 | 87 |
| 4 | HDFS | 135 | 56 | 34 | 34 | 61 |
| 5 | HDFS | 95 | 46 | 25 | 25 | 49 |
| 6 | BGL | 139 | 93 | 65 | 66 | 102 |
| 7 | BGL | 126 | 90 | 60 | 61 | 99 |
| 8 | BGL | 166 | 103 | 75 | 75 | 112 |
| 9 | BGL | 136 | 90 | 62 | 63 | 97 |
| 10 | BGL | 147 | 89 | 61 | 62 | 98 |
| 11 | long IDs | 170 | 95 | 59 | 57 | 102 |
| 12 | long IDs | 144 | 80 | 47 | 46 | 87 |
| 13 | long IDs | 157 | 84 | 53 | 53 | 87 |
| 14 | long IDs | 141 | 108 | 77 | 78 | 117 |
| 15 | long IDs | 205 | 123 | 85 | 87 | 131 |
| 16 | English | 86 | 16 | 16 | 16 | 16 |
| 17 | English | 84 | 15 | 15 | 15 | 15 |
| 18 | English | 71 | 14 | 14 | 14 | 14 |
| 19 | English | 74 | 13 | 13 | 13 | 13 |
| 20 | English | 88 | 17 | 17 | 17 | 17 |

Characters per token (higher = cheaper), mean over the 5 lines of each group:

| Group | qwen3 | phi4-mini | llama3.2:3b | gemma3:4b |
|---|---:|---:|---:|---:|
| HDFS | 1.93 | 3.37 | 3.35 | 1.83 |
| BGL | 1.53 | 2.21 | 2.18 | 1.40 |
| long IDs | 1.69 | 2.63 | 2.65 | 1.58 |
| English | 5.38 | 5.38 | 5.38 | 5.38 |

How Qwen3 splits three examples (one token per `|`):

- line 1: `0|8|1|1|0|9| |2|0|3|5|1|8| |1|4|3| INFO| dfs|.Data|Node|$|Data|X|ceiver|:| Re|ceiving| block| blk|_-|1|6|0|8|9|9|9|6|8|7|9|1|9|8|6|2|9|0|6| src|:| /|1|0|.|2|5|0|.|1|9|.|1|0|2|:|5|4|1|0|6| dest|:| /|1|0|.|2|5|0|.|1|9|.|1|0|2|:|5|0|0|1|0`
- line 13: `0|8|1|1|0|9| |2|0|3|5|1|9| |2|9| INFO| dfs|.F|S|Names|ystem|:| BLOCK|*| Name|System|.add|Stored|Block|:| block|Map| updated|:| |1|0|.|2|5|0|.|1|0|.|6|:|5|0|0|1|0| is| added| to| blk|_-|1|6|0|8|9|9|9|6|8|7|9|1|9|8|6|2|9|0|6| size| |9|1|1|7|8`
- line 16: `The| storage| node| stopped| responding|,| so| the| cluster| copied| its| data| to| other| machines|.`
