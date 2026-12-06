"""D1: unit tests for YOUR SimpleDrain (TESTER, written before the parser exists).

They skip until app/ml/simple_drain.py sets IMPLEMENTED = True; then they must all pass.

| ID  | Case                                         | Expected                                   |
|-----|----------------------------------------------|--------------------------------------------|
| P01 | identical lines                              | same cluster, template == line             |
| P02 | same template, different IPs                 | same cluster; IP position is <*> or masked |
| P03 | same template, different numbers             | same cluster                               |
| P04 | different token counts                       | different clusters                         |
| P05 | different constant words, same length        | different clusters (below threshold)       |
| P06 | similarity just above threshold              | merged                                     |
| P07 | similarity just below threshold              | not merged                                 |
| P08 | empty line                                   | no crash; returns a cluster id             |
| P09 | 10,000-token line                            | no crash, reasonable time                  |
| P10 | unicode text                                 | no crash; identical unicode lines cluster  |
| P11 | tabs and repeated spaces                     | tokenised like single spaces               |
| P12 | 100,000 lines of one template                | exactly one cluster                        |
| P13 | match() on a known line                      | that cluster's id; state unchanged         |
| P14 | match() on an unseen line                    | None                                       |
| P15 | save -> load round trip                      | same ids for the same lines                |
| P16 | template only gets more general              | a <*> never turns back into a constant     |
| P17 | cluster ids are stable                       | adding lines never changes earlier ids     |
| P18 | HDFS block IDs                               | blk_<id> lines with same text cluster      |
| P19 | shuffled sample: template count              | approx. equal (+-10%), not exactly equal:  |
|     |                                              | Drain is order-dependent (online merges)   |
| P20 | every add() returns an int cluster id        | 30 lines -> 30 int ids                     |

Rejection condition: any of P01-P04, P12, P13-P15 fails (correctness or persistence broken).
"""

from __future__ import annotations

import random
import time
from pathlib import Path

import pytest

from app.ml import simple_drain
from app.ml.simple_drain import SimpleDrain

pytestmark = pytest.mark.skipif(
    not simple_drain.IMPLEMENTED, reason="D1 (student, L0): SimpleDrain not implemented yet"
)

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"


def test_p01_identical_lines() -> None:
    p = SimpleDrain()
    a = p.add("Receiving block from source")
    b = p.add("Receiving block from source")
    assert a[0] == b[0]


def test_p02_same_template_different_ips() -> None:
    p = SimpleDrain()
    a, _ = p.add("Connection from 10.0.0.1 closed")
    b, template = p.add("Connection from 192.168.1.20 closed")
    assert a == b
    assert "10.0.0.1" not in template and "192.168.1.20" not in template


def test_p03_same_template_different_numbers() -> None:
    p = SimpleDrain()
    a, _ = p.add("PacketResponder 1 for block terminating")
    b, _ = p.add("PacketResponder 2 for block terminating")
    assert a == b


def test_p04_different_token_counts() -> None:
    p = SimpleDrain()
    a, _ = p.add("disk full on node")
    b, _ = p.add("disk full on node now")
    assert a != b


def test_p05_different_constants_same_length() -> None:
    p = SimpleDrain()
    a, _ = p.add("alpha beta gamma delta epsilon")
    b, _ = p.add("one two three four five")
    assert a != b


def test_p06_p07_threshold_boundary() -> None:
    # 4 tokens, first token equal (so both route to the same leaf).
    # 3/4 equal = 0.75 >= 0.7 -> merge ; 2/4 = 0.5 < 0.7 -> new cluster.
    p = SimpleDrain(sim_threshold=0.7)
    a, _ = p.add("start job alpha done")
    b, _ = p.add("start job beta done")
    assert a == b
    # At most 2/4 equal even if <*> counts as a match -> must not merge.
    c, _ = p.add("start task gamma end")
    assert c != a


def test_p08_empty_line() -> None:
    p = SimpleDrain()
    cid, _ = p.add("")
    assert cid is not None


def test_p09_very_long_line() -> None:
    p = SimpleDrain()
    line = " ".join(f"tok{i}" for i in range(10_000))
    t = time.perf_counter()
    p.add(line)
    p.add(line)
    assert time.perf_counter() - t < 5


def test_p10_unicode() -> None:
    p = SimpleDrain()
    a, _ = p.add("Ошибка диска на узле 5 — ✓")
    b, _ = p.add("Ошибка диска на узле 5 — ✓")
    assert a == b


def test_p11_whitespace_normalised() -> None:
    p = SimpleDrain()
    a, _ = p.add("job   started\tok")
    b, _ = p.add("job started ok")
    assert a == b


def test_p12_many_lines_one_template() -> None:
    p = SimpleDrain()
    ids = {p.add(f"Deleting block blk_{i} file /data/{i}")[0] for i in range(100_000)}
    assert len(ids) == 1


def test_p13_p14_match_is_read_only() -> None:
    p = SimpleDrain()
    cid, template = p.add("Served block to client")
    assert p.match("Served block to client") == cid
    assert p.match("completely different line of text here") is None
    cid2, template2 = p.add("Served block to client")
    assert (cid2, template2) == (cid, template)


def test_p15_save_load_round_trip(tmp_path: Path) -> None:
    p = SimpleDrain()
    lines = [f"Receiving block blk_{i} src: /10.0.0.{i % 9}:5001" for i in range(50)]
    lines += [f"Verification succeeded for blk_{i}" for i in range(50)]
    ids = [p.add(line)[0] for line in lines]
    path = tmp_path / "drain.json"
    p.save(path)
    q = SimpleDrain.load(path)
    assert [q.match(line) for line in lines] == [p.match(line) for line in lines]
    assert set(ids) == {q.match(line) for line in lines}


def test_p16_templates_only_generalise() -> None:
    p = SimpleDrain()
    p.add("user 1 logged in")
    _, t2 = p.add("user 2 logged in")
    _, t3 = p.add("user 1 logged in")
    assert t2 == t3


def test_p17_ids_stable() -> None:
    p = SimpleDrain()
    first, _ = p.add("node started")
    for i in range(100):
        p.add(f"other message {i} here")
    assert p.match("node started") == first


def test_p18_hdfs_block_ids() -> None:
    p = SimpleDrain()
    a, _ = p.add("Deleting block blk_-1608999687919862906 file /mnt/x")
    b, _ = p.add("Deleting block blk_7503483334202473044 file /mnt/y")
    assert a == b


@pytest.mark.skipif(not (SAMPLES / "HDFS_2k.log_structured.csv").exists(), reason="no sample")
def test_p19_shuffled_sample_template_count_close() -> None:
    import csv

    with (SAMPLES / "HDFS_2k.log_structured.csv").open(encoding="utf-8") as fh:
        lines = [row["Content"] for row in csv.DictReader(fh)]
    p1 = SimpleDrain()
    n1 = len({p1.add(line)[0] for line in lines})
    shuffled = lines[:]
    random.Random(0).shuffle(shuffled)
    p2 = SimpleDrain()
    n2 = len({p2.add(line)[0] for line in shuffled})
    assert abs(n1 - n2) <= max(2, 0.1 * n1)


def test_p20_ids_are_ints_and_every_line_gets_one() -> None:
    p = SimpleDrain()
    ids = [p.add(f"event {i % 3} kind {'a' if i % 2 else 'b'}")[0] for i in range(30)]
    assert len(ids) == 30 and all(isinstance(i, int) for i in ids)
