"""Load the runbook corpus (L0): ``runbooks/*.md`` with a small front-matter header.

Each file is one chunk: one idea, 80-200 words, with id, component, kind (``fault`` = about the
demo stack, ``distractor`` = deliberately unrelated), title and the source URL it was written
from. The text that is embedded and searched is ``title + body`` (the title carries the most
specific words).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK_DIR = ROOT / "runbooks"
FIELDS = ("id", "component", "kind", "title", "source_url")


@dataclass(frozen=True)
class Chunk:
    id: str
    component: str
    kind: str
    title: str
    source_url: str
    body: str

    @property
    def text(self) -> str:
        return f"{self.title}\n\n{self.body}"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def words(self) -> int:
        return len(self.body.split())


def parse_chunk(raw: str, name: str = "?") -> Chunk:
    if not raw.startswith("---\n"):
        raise ValueError(f"{name}: missing front matter")
    head, sep, body = raw[4:].partition("\n---\n")
    if not sep:
        raise ValueError(f"{name}: unterminated front matter")
    meta: dict[str, str] = {}
    for line in head.splitlines():
        key, colon, value = line.partition(":")
        if colon:
            meta[key.strip()] = value.strip()
    missing = [f for f in FIELDS if not meta.get(f)]
    if missing:
        raise ValueError(f"{name}: missing fields {missing}")
    if meta["kind"] not in ("fault", "distractor"):
        raise ValueError(f"{name}: kind must be fault or distractor")
    return Chunk(**{f: meta[f] for f in FIELDS}, body=body.strip())


def load_corpus(directory: Path = RUNBOOK_DIR) -> list[Chunk]:
    chunks = [
        parse_chunk(p.read_text(encoding="utf-8"), p.name) for p in sorted(directory.glob("*.md"))
    ]
    ids = [c.id for c in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate runbook ids")
    return chunks
