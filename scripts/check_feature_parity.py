"""Offline/online feature parity (I2/I3): the worker's featuriser must reproduce training features.

    python scripts/check_feature_parity.py --lines 3000000

Reads the first N raw HDFS lines, strips each header with ``split_line`` and maps the message to
the frozen training vocabulary with ``TemplateMatcher`` (the code the worker uses). For every block
whose events all lie inside the slice (same length as the offline session), the column sequence
must equal the offline sequence in data/processed/HDFS/sessions.npz. Exit 1 on any difference.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from app.ml.features import load_meta  # noqa: E402
from app.ml.logformat import split_line  # noqa: E402
from app.ml.serving import TemplateMatcher  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--lines", type=int, default=3_000_000)
    ap.add_argument("--raw", default=str(ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"))
    args = ap.parse_args(argv)
    proc = ROOT / "data" / "processed" / "HDFS"
    vocab = load_meta(proc / "features")["vocabulary_template_ids"]
    texts = json.loads((proc / "templates.json").read_text(encoding="utf-8"))
    matcher = TemplateMatcher([texts[str(t)] for t in vocab])
    seqs: dict[str, list[int]] = {}
    with open(args.raw, encoding="utf-8", errors="replace") as fh:
        for line in itertools.islice(fh, args.lines):
            msg = split_line(line)
            col = matcher.column(msg.content)
            for k in msg.session_keys:
                seqs.setdefault(k, []).append(col)
    with np.load(proc / "sessions.npz", allow_pickle=False) as z:
        keys, off, ev = z["keys"], z["offsets"], z["events"]
    table = np.zeros(max(vocab) + 1, dtype=np.int64)
    table[np.asarray(vocab)] = np.arange(1, len(vocab) + 1)
    pos = {k: i for i, k in enumerate(keys.tolist())}
    same = diff = incomplete = 0
    for k, s in seqs.items():
        i = pos.get(k)
        if i is None:
            continue
        offline = ev[off[i] : off[i + 1]]
        if len(offline) != len(s):
            incomplete += 1
            continue
        cols = [int(table[t]) if t < len(table) else 0 for t in offline]
        same += cols == s
        diff += cols != s
    print(
        f"lines {args.lines:,}: complete blocks {same + diff:,}, identical {same:,}, "
        f"different {diff:,} (incomplete in this slice: {incomplete:,})"
    )
    return 1 if diff or not same else 0


if __name__ == "__main__":
    raise SystemExit(main())
