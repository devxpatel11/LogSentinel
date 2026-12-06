"""Simplified Drain parser (D1) -- STUDENT TASK, AI level L0 (write it yourself).

Interface required by the masterbook (D1 step 1) and used by app/ml/parser.py and the tests in
tests/test_parser.py. Only the signatures are given here; the algorithm is yours:

    mask -> tokenise -> route by token count -> route by first 1-2 tokens ->
    at the leaf compare with each cluster template (share of equal tokens) ->
    similarity >= threshold: merge, replace differing tokens with <*>; else new cluster

Read first: Drain3 README (https://github.com/logpai/Drain3) and the Drain paper (He et al.,
ICWS 2017). Do NOT read the drain3 source until after your own evaluation in D2.
When you have implemented it, set IMPLEMENTED = True so the unit tests stop skipping.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

IMPLEMENTED = False
WILDCARD = "<*>"


@dataclass
class LogCluster:
    id: int
    template_tokens: list[str] = field(default_factory=list)
    size: int = 0

    @property
    def template(self) -> str:
        return " ".join(self.template_tokens)


class SimpleDrain:
    def __init__(self, depth: int = 4, sim_threshold: float = 0.5) -> None:
        self.depth = depth
        self.sim_threshold = sim_threshold
        # TODO(student, D1): your tree and cluster storage

    def add(self, line: str) -> tuple[int, str]:
        """Training mode: route the line, update or create a cluster.

        Returns (cluster_id, template).
        """
        raise NotImplementedError("D1 is a student task (L0)")

    def match(self, line: str) -> int | None:
        """Inference only: return the matching cluster id, or None. Never changes state."""
        raise NotImplementedError("D1 is a student task (L0)")

    def save(self, path: str | Path) -> None:
        """Write all clusters (and settings) to a JSON file."""
        raise NotImplementedError("D1 is a student task (L0)")

    @classmethod
    def load(cls, path: str | Path) -> SimpleDrain:
        """Rebuild a parser from a JSON file written by save()."""
        raise NotImplementedError("D1 is a student task (L0)")
