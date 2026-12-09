"""Build the labelled triage benchmark (K3): evidence bundles + rule-assigned labels.

    python scripts/build_triage_benchmark.py [--per-tag 12] [--hdfs 60]

Sources (docs/LABELLING_GUIDE.md has the full mapping and its weaknesses):
* BGL: every alert line carries a ground-truth tag in column 1 (KERNDTLB, APPSEV, ...). Anchors
  are alert lines, at most ``--per-tag`` per tag, spread over the whole log and at least 30 min
  apart. Around each anchor all lines of [-60 s, +120 s] are read; each node is one session
  (score = its fraction of alert lines; non-alert nodes are ignored), sessions are grouped with
  the K1 rule and the incident containing the anchor becomes a bundle. The tag column is
  REMOVED from every line (it is the label; leaving it would give the answer away).
* HDFS: anomalous blocks (anomaly_label.csv), spread over the log; grouped with the K1 rule.

Label = the category of the bundle's evidence: each bundle line votes with the category of its
source (BGL tag mapping / HDFS exception rule) weighted by its repeat count; the winner needs at
least 60% of the votes, else ``unknown``. Lines from non-alert BGL nodes or plain HDFS lines do
not vote. These are SILVER labels (rules over dataset tags), reviewed by hand; the K3 agreement
check measures how well a second labeller, using only the guide, reproduces them.

Split: per (source, label) group, bundles sorted by time; the earlier half is ``dev`` (prompt
tuning), the later half ``heldout`` (evaluated once). Grouping by source matters: every HDFS
bundle (2008) is later than every BGL bundle (2005), so a per-label time split put all HDFS
network bundles in held-out and none in dev. Few-shot examples are taken from dev only.

Outputs: data/processed/triage/bundles.jsonl (log text: not committed, LogHub terms) and
benchmark/triage/labels.csv (ids, source, label, split, label votes, bundle sha256: committed).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.incidents.bundle import (  # noqa: E402
    AnomalousSession,
    Event,
    Rarity,
    _Pseudonyms,
    build_bundle,
    bundle_json,
    clean,
    group_incidents,
)
from app.llm.tokens import token_counter  # noqa: E402
from app.ml.logformat import split_line  # noqa: E402
from app.ml.serving import mask  # noqa: E402

BGL = ROOT / "data" / "raw" / "BGL" / "BGL.log"
HDFS = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"
HDFS_LABELS = ROOT / "data" / "raw" / "HDFS_v1" / "preprocessed" / "anomaly_label.csv"
OUT_DATA = ROOT / "data" / "processed" / "triage"
OUT_REPO = ROOT / "benchmark" / "triage"

# BGL alert tag -> category (LABELLING_GUIDE.md section 3). None = not an incident.
BGL_MAP = {
    # network: the interconnect / socket path failed
    "APPREAD": "network", "APPSEV": "network", "APPRES": "network", "APPTO": "network",
    "KERNREC": "network", "KERNSOCK": "network", "KERNCON": "network", "KERNNOETH": "network",
    "LINKDISC": "network", "LINKIAP": "network", "LINKPAP": "network", "LINKBLL": "network",
    "APPTORUS": "network",
    # storage: filesystem / I/O
    "KERNMNTF": "storage", "KERNMNT": "storage", "APPOUT": "storage",
    # configuration: every APPALLOC / APPUNAV / APPBUSY / APPCHILD line in BGL (3,024) is the same
    # message, "ciod: Error creating node map from file <F>: <errno text>", after a line saying
    # the job's node-map file is malformed ("Unexpected eof", "X coordinate 8 exceeds physical
    # dimension 8", "Missing or invalid fields"). The errno text ("Cannot allocate memory", "No
    # child processes", "Resource temporarily unavailable", "Device or resource busy") varies for
    # the same failure, so it is not the cause: a wrong input file = configuration. Changed from
    # resource_exhaustion after the dev v1 error review (LABELLING_GUIDE.md section 4, review 2).
    "APPALLOC": "configuration", "APPUNAV": "configuration",
    "APPBUSY": "configuration", "APPCHILD": "configuration",
    # application / kernel software failure (incl. CPU memory-access exceptions: KERNSTOR's
    # "data storage interrupt" is a page-fault-like exception, NOT a disk problem)
    "KERNDTLB": "application_error", "KERNSTOR": "application_error",
    "KERNTERM": "application_error", "KERNRTSP": "application_error",
    "KERNPAN": "application_error", "KERNMICRO": "application_error",
    "KERNRTSA": "application_error", "KERNPROG": "application_error",
    "KERNFLOAT": "application_error", "KERNTLBE": "application_error",
    "KERNEXT": "application_error", "MASABNORM": "application_error",
    "MONNULL": "application_error", "MONILL": "application_error",
    # hardware (machine check, memory bits, power): no taxonomy class -> unknown
    "KERNMC": "unknown", "KERNBIT": "unknown", "KERNPOW": "unknown", "KERNSERV": "unknown",
    "MONPOW": "unknown", "MMCS": "unknown",
    "MASNORM": None,  # "exited normally": not an incident
}  # fmt: skip

HDFS_RULES = [  # first match wins; applied to each line of an anomalous block
    (re.compile(r"No space left|disk full", re.I), "storage"),
    # block TRANSFER failures: the stream from / to another node broke (hand review, K3)
    (re.compile(r"SocketTimeoutException|Connection reset|timed out|Broken pipe|"
                r"Connection refused|ClosedByInterruptException|EOFException|"
                r"Could not read from stream|Got exception while serving", re.I), "network"),
    (re.compile(r"is not valid|not found in volumeMap|BlockInfo not found|Corrupt|checksum",
                re.I), "storage"),
    (re.compile(r"Exception|Error", re.I), "application_error"),
]  # fmt: skip


def bgl_fields(line: str) -> tuple[str, int, str, str] | None:
    """(tag, epoch, node, text without the tag column)."""
    p = line.rstrip("\n").split(" ", 4)
    if len(p) < 5 or not p[1].isdigit():
        return None
    return p[0], int(p[1]), p[3], line.rstrip("\n").split(" ", 1)[1]


IP_NAME = re.compile(r"<IP-\d+>")


def key(text: str) -> str:
    """Line identity for label votes: pseudonym numbers depend on the bundle, so drop them."""
    return IP_NAME.sub("<IP>", text)


def hdfs_category(line: str) -> str | None:
    for rx, cat in HDFS_RULES:
        if rx.search(line):
            return cat
    return None


def vote(bundle, source_cat: dict[str, str | None]) -> tuple[str, dict[str, int]]:  # type: ignore[no-untyped-def]
    votes: Counter[str] = Counter()
    for ln in bundle.lines:
        cat = source_cat.get(key(ln.text))
        if cat:
            votes[cat] += ln.repeats
    if not votes:
        return "unknown", {}
    top, n = votes.most_common(1)[0]
    return (top if n >= 0.6 * sum(votes.values()) else "unknown"), dict(votes)


def bgl_bundles(per_tag: int, counter, rarity_counts: Counter) -> list[dict]:  # type: ignore[no-untyped-def]
    # pass 1: anchors per tag, spread over time and >= 30 min apart
    by_tag: dict[str, list[tuple[int, int]]] = defaultdict(list)
    with BGL.open(encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            f = bgl_fields(line)
            if f is None:
                continue
            rarity_counts[mask(f[3].split(" ", 8)[-1])] += 1
            if f[0] != "-" and BGL_MAP.get(f[0]) is not None:
                by_tag[f[0]].append((f[1], i))
    anchors: list[tuple[int, str]] = []
    for tag in sorted(by_tag):
        hits = by_tag[tag]
        step = max(1, len(hits) // (per_tag * 4))
        picked: list[int] = []
        for ts, _ in hits[::step]:
            if all(abs(ts - p) >= 1800 for p in picked):
                picked.append(ts)
            if len(picked) == per_tag:
                break
        anchors += [(ts, tag) for ts in picked]
    anchors.sort()
    wins = [(ts - 60, ts + 120, ts, tag) for ts, tag in anchors]
    # pass 2: collect the windows
    lines_in: dict[int, list[tuple[str, int, str, str]]] = defaultdict(list)
    with BGL.open(encoding="utf-8", errors="replace") as fh:
        k = 0
        for line in fh:
            f = bgl_fields(line)
            if f is None:
                continue
            while k < len(wins) and wins[k][1] < f[1]:
                k += 1
            if k == len(wins):
                break
            j = k
            while j < len(wins) and wins[j][0] <= f[1]:
                if f[1] <= wins[j][1]:
                    lines_in[j].append(f)
                j += 1
    rarity = Rarity(rarity_counts)
    out = []
    for j, (_, _, anchor_ts, tag) in enumerate(wins):
        per_node: dict[str, list[Event]] = defaultdict(list)
        alerts: Counter[str] = Counter()
        cats: dict[str, str | None] = {}
        for t, ts, node, text in lines_in[j]:
            msg = text.split(" ", 8)[-1]
            per_node[node].append(Event(datetime.fromtimestamp(ts, UTC), text, mask(msg)))
            if t != "-":
                alerts[node] += 1
        sessions = [AnomalousSession(n, alerts[n] / len(ev), tuple(ev))
                    for n, ev in sorted(per_node.items()) if alerts[n]]  # fmt: skip
        if not sessions:
            continue
        anchor_dt = datetime.fromtimestamp(anchor_ts, UTC)
        incs = group_incidents(sessions, rarity, gap=timedelta(minutes=10))
        inc = next((i for i in incs if any(s.start <= anchor_dt <= s.end for s in i.sessions)),
                   incs[0])  # fmt: skip
        b = build_bundle(inc, rarity, counter)
        p = _Pseudonyms()  # same cleaning as the bundle, IP numbering ignored (key())
        for t, _, _, text in lines_in[j]:
            cats.setdefault(key(clean(text, p)), BGL_MAP.get(t) if t != "-" else None)
        out.append({"bundle": b, "cats": cats, "source": "BGL", "anchor_tag": tag})
    return out


def hdfs_bundles(n: int, counter, rarity_counts: Counter) -> list[dict]:  # type: ignore[no-untyped-def]
    labels = [r["BlockId"] for r in csv.DictReader(HDFS_LABELS.open()) if r["Label"] == "Anomaly"]
    step = max(1, len(labels) // n)
    wanted = set(labels[::step][:n])
    events: dict[str, list[Event]] = defaultdict(list)
    with HDFS.open(encoding="utf-8") as fh:
        for line in fh:
            m = split_line(line.rstrip("\n"))
            t = mask(m.content)
            rarity_counts[t] += 1
            for k in m.session_keys:
                if k in wanted:
                    ts = datetime.strptime(line[:13], "%y%m%d %H%M%S").replace(tzinfo=UTC)
                    events[k].append(Event(ts, line.rstrip("\n"), t))
    rarity = Rarity(rarity_counts)
    out = []
    for k in sorted(events, key=lambda b: (events[b][0].ts, b)):
        inc = group_incidents([AnomalousSession(k, 1.0, tuple(events[k]))], rarity)[0]
        b = build_bundle(inc, rarity, counter)
        p = _Pseudonyms()  # same cleaning as the bundle, IP numbering ignored (key())
        cats = {key(clean(e.line, p)): hdfs_category(e.line) for e in events[k]}
        out.append({"bundle": b, "cats": cats, "source": "HDFS", "anchor_tag": ""})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--per-tag", type=int, default=12)
    ap.add_argument("--hdfs", type=int, default=60)
    args = ap.parse_args(argv)
    counter = token_counter()
    items = bgl_bundles(args.per_tag, counter, Counter()) + hdfs_bundles(args.hdfs, counter,
                                                                          Counter())  # fmt: skip
    seen, rows, records = set(), [], []
    for it in items:
        b = it["bundle"]
        if b.incident_id in seen:  # two anchors in one incident: keep the first
            continue
        seen.add(b.incident_id)
        label, votes = vote(b, it["cats"])
        raw = bundle_json(b)
        rows.append({"incident_id": b.incident_id, "source": it["source"],
                     "anchor_tag": it["anchor_tag"], "window_start": b.window_start.isoformat(),
                     "lines": len(b.lines), "tokens": b.token_count, "label": label,
                     "votes": json.dumps(votes, sort_keys=True),
                     "sha256": hashlib.sha256(raw).hexdigest()})  # fmt: skip
        records.append(raw.decode("utf-8"))
    by_label: dict[str, list[dict]] = defaultdict(list)
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by_label[r["label"]].append(r)
        groups[(r["source"], r["label"])].append(r)
    for group in groups.values():
        group.sort(key=lambda r: (r["window_start"], r["incident_id"]))
        for i, r in enumerate(group):
            r["split"] = "dev" if i < (len(group) + 1) // 2 else "heldout"
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_REPO.mkdir(parents=True, exist_ok=True)
    (OUT_DATA / "bundles.jsonl").write_text("\n".join(records) + "\n", encoding="utf-8")
    with (OUT_REPO / "labels.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["source"], r["window_start"],
                                                 r["incident_id"])))  # fmt: skip
    tab = Counter((r["label"], r["split"]) for r in rows)
    print(f"{len(rows)} bundles ({sum(r['source'] == 'BGL' for r in rows)} BGL, "
          f"{sum(r['source'] == 'HDFS' for r in rows)} HDFS)")  # fmt: skip
    for label in sorted(by_label):
        print(f"  {label:20s} dev {tab[(label, 'dev')]:3d}  heldout {tab[(label, 'heldout')]:3d}")
    print(f"max tokens {max(r['tokens'] for r in rows)}; max lines {max(r['lines'] for r in rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
