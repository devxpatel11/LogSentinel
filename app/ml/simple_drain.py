"""Simplified Drain parser (D1): a fixed-depth parse tree for online log-template mining.

Algorithm (He et al., "Drain: An Online Log Parsing Approach with Fixed Depth Tree", ICWS 2017):

    1. mask      replace obviously variable shapes (IP, block ID, hex, integer) with named tags
    2. tokenise  split on any whitespace (tabs and repeated spaces count as one separator)
    3. route     level 1 = token count, then the first (depth - 3) tokens, then the leaf layer.
                 Depth counts root, length layer, token layers and the leaf (as in the paper and
                 drain3), so the default depth 4 routes by token count and the first token.
                 A token containing a digit routes to the wildcard child, because numbers are
                 almost always parameters. A node with max_children children also sends new
                 tokens to the wildcard child, so a burst of unusual words cannot blow up the tree.
    4. compare   at the leaf, similarity = share of positions where template token == line token
                 (a <*> in the template is NOT counted as equal, as in the paper; ties prefer the
                 template with more <*>, i.e. the more general one).
    5. update    similarity >= threshold: merge, replace differing tokens with <*>;
                 otherwise create a new cluster in that leaf.

Cluster ids are assigned 1, 2, 3, ... in creation order and never change, so they can be stored as
stable template ids. Templates only ever become more general (a <*> never turns back into a word).
``match`` uses the same routing and comparison but never changes state (inference mode).

Complexity: routing is O(depth); the leaf comparison is O(clusters in leaf x tokens), and leaves
stay small because lines are partitioned by length and leading tokens first.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.ml.masking import MASKS

IMPLEMENTED = True
WILDCARD = "<*>"
FORMAT_VERSION = 1

_COMPILED_MASKS = [(re.compile(rx), f"<{name}>") for name, rx in MASKS]
_HAS_DIGIT = re.compile(r"\d")


def mask(line: str) -> str:
    """Replace variable shapes with tags; specific shapes first (see app/ml/masking.py)."""
    for rx, tag in _COMPILED_MASKS:
        line = rx.sub(tag, line)
    return line


def tokenise(line: str) -> list[str]:
    return mask(line).split()


@dataclass
class LogCluster:
    id: int
    template_tokens: list[str] = field(default_factory=list)
    size: int = 0

    @property
    def template(self) -> str:
        return " ".join(self.template_tokens)


@dataclass
class _Node:
    """Internal tree node. Inner nodes use ``children``; leaves hold ``cluster_ids``."""

    children: dict[str, _Node] = field(default_factory=dict)
    cluster_ids: list[int] = field(default_factory=list)

    def to_json(self) -> dict:
        out: dict = {}
        if self.children:
            out["c"] = {k: v.to_json() for k, v in self.children.items()}
        if self.cluster_ids:
            out["ids"] = self.cluster_ids
        return out

    @classmethod
    def from_json(cls, data: dict) -> _Node:
        return cls(
            children={k: cls.from_json(v) for k, v in data.get("c", {}).items()},
            cluster_ids=list(data.get("ids", [])),
        )


class SimpleDrain:
    def __init__(self, depth: int = 4, sim_threshold: float = 0.5, max_children: int = 100) -> None:
        if depth < 3:
            raise ValueError("depth must be >= 3 (root, length layer and leaf layer)")
        if not 0.0 <= sim_threshold <= 1.0:
            raise ValueError("sim_threshold must be within [0, 1]")
        self.depth = depth
        self.sim_threshold = sim_threshold
        self.max_children = max_children
        self.root = _Node()
        self.clusters: dict[int, LogCluster] = {}

    # ---- routing -------------------------------------------------------------------------------
    @property
    def _prefix_levels(self) -> int:
        return self.depth - 3

    def _route_key(self, token: str) -> str:
        return WILDCARD if _HAS_DIGIT.search(token) else token

    def _leaf(self, tokens: list[str], create: bool) -> _Node | None:
        """Walk (and optionally grow) the tree to the leaf for these tokens."""
        node = self.root
        length_key = str(len(tokens))
        if length_key not in node.children:
            if not create:
                return None
            node.children[length_key] = _Node()
        node = node.children[length_key]

        for token in tokens[: self._prefix_levels]:
            key = self._route_key(token)
            if key in node.children:
                node = node.children[key]
                continue
            if not create:
                # unseen token: a line may still belong under the wildcard branch
                if WILDCARD not in node.children:
                    return None
                node = node.children[WILDCARD]
                continue
            if len(node.children) >= self.max_children - 1 and WILDCARD != key:
                key = WILDCARD  # node full: overflow into the wildcard child
            node = node.children.setdefault(key, _Node())
        return node

    # ---- comparison ----------------------------------------------------------------------------
    @staticmethod
    def _similarity(template: list[str], tokens: list[str]) -> tuple[float, int]:
        """(share of equal non-wildcard positions, number of wildcards). Same length assumed."""
        if not tokens:
            return 1.0, 0
        equal = wildcards = 0
        for t, tok in zip(template, tokens, strict=True):
            if t == WILDCARD:
                wildcards += 1
            elif t == tok:
                equal += 1
        return equal / len(tokens), wildcards

    def _best_cluster(self, leaf: _Node, tokens: list[str]) -> LogCluster | None:
        best: LogCluster | None = None
        best_key = (-1.0, -1)
        for cid in leaf.cluster_ids:
            cluster = self.clusters[cid]
            key = self._similarity(cluster.template_tokens, tokens)
            if key > best_key:
                best, best_key = cluster, key
        if best is None or best_key[0] < self.sim_threshold:
            return None
        return best

    # ---- public API ----------------------------------------------------------------------------
    def add(self, line: str) -> tuple[int, str]:
        """Training mode: route the line, update or create a cluster. Returns (id, template)."""
        tokens = tokenise(line)
        leaf = self._leaf(tokens, create=True)
        assert leaf is not None
        cluster = self._best_cluster(leaf, tokens)
        if cluster is None:
            cluster = LogCluster(id=len(self.clusters) + 1, template_tokens=list(tokens))
            self.clusters[cluster.id] = cluster
            leaf.cluster_ids.append(cluster.id)
        else:
            cluster.template_tokens = [
                t if t == tok else WILDCARD
                for t, tok in zip(cluster.template_tokens, tokens, strict=True)
            ]
        cluster.size += 1
        return cluster.id, cluster.template

    def match(self, line: str) -> int | None:
        """Inference only: the matching cluster id, or None. Never changes state."""
        tokens = tokenise(line)
        leaf = self._leaf(tokens, create=False)
        if leaf is None:
            return None
        cluster = self._best_cluster(leaf, tokens)
        return cluster.id if cluster else None

    def template_of(self, cluster_id: int) -> str:
        return self.clusters[cluster_id].template

    def save(self, path: str | Path) -> None:
        """Write settings, clusters and the tree to a JSON file (UTF-8, human-readable)."""
        data = {
            "format": FORMAT_VERSION,
            "depth": self.depth,
            "sim_threshold": self.sim_threshold,
            "max_children": self.max_children,
            "clusters": [
                {"id": c.id, "template": c.template_tokens, "size": c.size}
                for c in self.clusters.values()
            ],
            "tree": self.root.to_json(),
        }
        Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> SimpleDrain:
        """Rebuild a parser from a JSON file written by save()."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("format") != FORMAT_VERSION:
            raise ValueError(f"unsupported SimpleDrain state format {data.get('format')!r}")
        parser = cls(
            depth=data["depth"],
            sim_threshold=data["sim_threshold"],
            max_children=data["max_children"],
        )
        for c in data["clusters"]:
            parser.clusters[c["id"]] = LogCluster(c["id"], list(c["template"]), c["size"])
        parser.root = _Node.from_json(data["tree"])
        return parser
