"""Build count vectors, sequences and chronological splits from sessions (E2).

    python ml/training/build_features.py --dataset HDFS
    python ml/training/build_features.py --dataset BGL

Reads data/processed/<DS>/sessions.npz (from build_sessions.py) and writes
data/processed/<DS>/features/: {train,val,test}_counts.npz (SciPy CSR), {split}_seq.npz,
train_normal_idx.npy and meta.json (cut times, vocabulary, counts, anomaly rate per split).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.ml.features import build  # noqa: E402
from app.ml.sessions import SessionSet  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], required=True)
    ap.add_argument("--root", type=Path, default=ROOT / "data/processed")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)
    base = args.root / args.dataset
    sessions = SessionSet.load(base / "sessions.npz")
    meta = build(sessions, base / "features", seed=args.seed)
    meta = {k: v for k, v in meta.items() if k != "vocabulary_template_ids"}
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
