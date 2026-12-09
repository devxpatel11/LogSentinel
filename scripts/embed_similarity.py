"""Embeddings and cosine similarity on runbook-style sentences (J1).

    python scripts/embed_similarity.py [--model nomic-embed-text] [--url http://localhost:11434]

20 sentences = 10 topics x 2 paraphrases written for this test (no copied runbook text). Each is
embedded through Ollama's /api/embed. Check: for each topic, the paraphrase pair (related) must
be more similar than the first sentence paired with the NEXT topic's paraphrase (unrelated);
masterbook pass mark: at least 8 of 10. Also prints the full 20 x 20 cosine matrix summary.
nomic-embed-text expects a task prefix (model card: search_query / search_document / clustering /
classification); "clustering: " is the one meant for symmetric similarity.
Writes reports/llm/embeddings_similarity.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "llm"

TOPICS = [
    ("disk full", "The data volume is full; delete old log archives to free space.",
     "No space left on the device: remove rotated logs so writes can continue."),
    ("memory", "The process was killed because it ran out of memory.",
     "The kernel's OOM killer terminated the service after RAM was exhausted."),
    ("db down", "The application cannot connect to the database server.",
     "Connection to Postgres refused: check whether the database container is running."),
    ("network latency", "Requests between services are slow because of packet loss.",
     "High network delay between nodes is causing timeouts on remote calls."),
    ("bad config", "The service failed to start after a typo in its configuration file.",
     "A wrong setting in the config prevents the application from booting."),
    ("cpu", "CPU usage is at 100% and every request is queued.",
     "The processor is saturated, so the server responds very slowly."),
    ("dependency 5xx", "The upstream payment API keeps returning 503 errors.",
     "A downstream service we depend on answers with server errors."),
    ("pool exhausted", "All database connections in the pool are in use; new queries wait.",
     "The connection pool has no free connections left for incoming requests."),
    ("security", "Many failed SSH logins from one unknown address suggest a brute-force attack.",
     "Repeated authentication failures from a single foreign IP look like an intrusion attempt."),
    ("hdfs block", "A data block replica could not be written to the datanode.",
     "Writing the block to one of the storage nodes failed during replication."),
]  # fmt: skip


def embed(texts: list[str], model: str, url: str) -> np.ndarray:
    r = httpx.post(
        f"{url}/api/embed",
        json={"model": model, "input": [f"clustering: {t}" for t in texts]},
        timeout=300,
    )
    r.raise_for_status()
    e = np.array(r.json()["embeddings"], dtype=float)
    return e / np.linalg.norm(e, axis=1, keepdims=True)  # unit length: cosine = dot product


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--model", default="nomic-embed-text")
    ap.add_argument("--url", default="http://localhost:11434")
    args = ap.parse_args(argv)
    texts = [s for _, a, b in TOPICS for s in (a, b)]
    t0 = time.perf_counter()
    try:
        e = embed(texts, args.model, args.url)
    except httpx.HTTPError as exc:
        print(f"Ollama not reachable or model missing: {exc}", file=sys.stderr)
        return 2
    secs = time.perf_counter() - t0
    cos = e @ e.T
    rows, wins = [], 0
    n = len(TOPICS)
    for i, (name, _, _) in enumerate(TOPICS):
        a, b = 2 * i, 2 * i + 1
        other = 2 * ((i + 1) % n) + 1
        related, unrelated = float(cos[a, b]), float(cos[a, other])
        wins += related > unrelated
        rows.append({"topic": name, "related": related, "unrelated_topic": TOPICS[(i + 1) % n][0],
                     "unrelated": unrelated, "ok": related > unrelated})  # fmt: skip
        print(f"{name:16s} related {related:.3f}  vs {TOPICS[(i + 1) % n][0]:16s} {unrelated:.3f}"
              f"  {'OK' if related > unrelated else 'FAIL'}")  # fmt: skip
    off = cos[~np.eye(len(texts), dtype=bool)]
    pairs = np.array([cos[2 * i, 2 * i + 1] for i in range(n)])
    print(f"\n{wins}/{n} related pairs beat their unrelated pair (pass mark 8)")
    print(f"mean cosine: paraphrase pairs {pairs.mean():.3f}; all other pairs {off.mean():.3f}")
    print(f"dimension {e.shape[1]}; 20 sentences embedded in {secs:.1f} s")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "embeddings_similarity.json").write_text(
        json.dumps({"model": args.model, "dimension": int(e.shape[1]), "seconds": round(secs, 2),
                    "wins": int(wins), "pairs": rows,
                    "mean_related": float(pairs.mean()), "mean_all_other": float(off.mean())},
                   indent=2), encoding="utf-8")  # fmt: skip
    return 0 if wins >= 8 else 1


if __name__ == "__main__":
    raise SystemExit(main())
