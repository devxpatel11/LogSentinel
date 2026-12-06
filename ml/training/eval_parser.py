"""Evaluate a log parser on the LogHub 2k annotated samples (D2).

    python ml/training/eval_parser.py --dataset HDFS --parser drain3
    python ml/training/eval_parser.py --dataset BGL  --parser own --errors 10
    python ml/training/eval_parser.py --dataset HDFS --parser drain3 --throughput 100000
    python ml/training/eval_parser.py --dataset HDFS --parser own --quick   # health check

Input: data/samples/<DATASET>_2k.log_structured.csv, columns ``Content`` (message after the
header) and ``EventId`` (ground-truth template id). The parser sees only Content, in file order.
Output: grouping accuracy, predicted vs true template count, lines/s; a JSON copy goes to
reports/parsing/<dataset>_<parser>.json.

Caveat: the 2k samples are small and were used by LogHub to tune parsers; numbers on them do not
transfer automatically to the full 11M-line HDFS log.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.ml.parse_eval import grouping_accuracy  # noqa: E402
from app.ml.parser import get_parser  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
RAW = {
    "HDFS": ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log",
    "BGL": ROOT / "data" / "raw" / "BGL" / "BGL.log",
}


def load_sample(dataset: str) -> tuple[list[str], list[str], list[str]]:
    path = SAMPLES / f"{dataset}_2k.log_structured.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return (
        [r["Content"] for r in rows],
        [r["EventId"] for r in rows],
        [r["EventTemplate"] for r in rows],
    )


def error_analysis(contents, truth, pred, true_templates, n: int) -> list[dict]:
    """Pick up to n wrong messages, spread over different true templates."""
    truth_sizes = Counter(truth)
    members: dict = defaultdict(list)
    for i, p in enumerate(pred):
        members[p].append(i)
    wrong: list[dict] = []
    seen_templates: set[str] = set()
    for idxs in members.values():
        labels = {truth[i] for i in idxs}
        ok = len(labels) == 1 and truth_sizes[truth[idxs[0]]] == len(idxs)
        if ok:
            continue
        kind = "merged" if len(labels) > 1 else "split"
        i = idxs[0]
        if truth[i] in seen_templates:
            continue
        seen_templates.add(truth[i])
        wrong.append(
            {
                "kind": kind,
                "message": contents[i][:160],
                "true_template": true_templates[i],
                "pred_cluster_size": len(idxs),
                "true_group_size": truth_sizes[truth[i]],
                "true_labels_in_pred_cluster": sorted(labels)[:5],
            }
        )
        if len(wrong) >= n:
            break
    return wrong


def throughput(dataset: str, parser_name: str, n: int) -> int:
    path = RAW[dataset]
    if not path.exists():
        print(f"raw log not found: {path}", file=sys.stderr)
        return 2
    parser = get_parser(parser_name)
    with path.open(encoding="utf-8", errors="replace") as fh:
        # message part after the header, like the Content column ("...: message")
        lines = [ln.rstrip("\n").split(": ", 1)[-1] for ln in islice(fh, n)]
    t = time.perf_counter()
    for line in lines:
        parser.parse(line)
    elapsed = time.perf_counter() - t
    print(
        f"dataset={dataset} parser={parser_name} lines={len(lines)} "
        f"seconds={elapsed:.2f} lines_per_s={len(lines) / elapsed:.0f}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", choices=["HDFS", "BGL"], required=True)
    ap.add_argument("--parser", choices=["own", "drain3"], required=True)
    ap.add_argument("--errors", type=int, default=0, help="print N wrong messages for analysis")
    ap.add_argument("--quick", action="store_true", help="first 500 lines only (health check)")
    ap.add_argument(
        "--throughput",
        type=int,
        default=0,
        metavar="N",
        help="instead: parse the first N lines of the raw log and report lines/s",
    )
    args = ap.parse_args(argv)

    try:
        if args.throughput:
            return throughput(args.dataset, args.parser, args.throughput)
        parser = get_parser(args.parser)
    except NotImplementedError as exc:
        print(f"SKIP: {exc}", file=sys.stderr)
        return 3

    contents, truth, true_templates = load_sample(args.dataset)
    if args.quick:
        contents, truth, true_templates = contents[:500], truth[:500], true_templates[:500]

    t = time.perf_counter()
    pred = [parser.parse(line).template_id for line in contents]
    elapsed = time.perf_counter() - t
    ga = grouping_accuracy(truth, pred)
    result = {
        "dataset": args.dataset,
        "parser": args.parser,
        "lines": len(contents),
        "grouping_accuracy": round(ga, 4),
        "templates_predicted": len(set(pred)),
        "templates_true": len(set(truth)),
        "lines_per_s": round(len(contents) / elapsed),
        "quick": args.quick,
    }
    print(" ".join(f"{k}={v}" for k, v in result.items()))
    if args.errors:
        result["errors"] = error_analysis(contents, truth, pred, true_templates, args.errors)
        for e in result["errors"]:
            print(json.dumps(e, ensure_ascii=False))
    if not args.quick:
        out = ROOT / "reports" / "parsing" / f"{args.dataset}_{args.parser}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
