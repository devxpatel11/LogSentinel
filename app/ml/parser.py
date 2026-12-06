"""Parser interface, two implementations, and persistent template IDs (D3).

    LogParser.parse(line) -> ParsedLine(template_id, template, params)

Callers (the Week 4 pipeline) depend only on ``LogParser``; ``PARSER=own|drain3`` picks the
implementation (dependency inversion: swapping parsers is configuration, not a code change).

Template IDs are database IDs from the ``templates`` table, keyed by (parser, cluster_id). A
Drain cluster keeps its ID while its template text generalises (``a 1`` -> ``a <*>``), so the
template row is updated in place and every line keeps the same template_id. The parser's own state
(its tree and clusters) is saved as a snapshot in ``parser_state`` by ``checkpoint()``, so a
restarted process continues exactly where the previous one stopped.
"""

from __future__ import annotations

import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.ml.masking import MASKS

WILDCARD = "<*>"


@dataclass(frozen=True)
class ParsedLine:
    template_id: int
    template: str
    params: list[str] = field(default_factory=list)


class TemplateStore(Protocol):
    """Where template IDs and parser snapshots live (Postgres in production, memory in tests)."""

    def load_templates(self, parser: str) -> dict[int, tuple[int, str]]: ...
    def upsert_template(self, parser: str, cluster_id: int, text: str) -> int: ...
    def load_state(self, parser: str) -> bytes | None: ...
    def save_state(self, parser: str, state: bytes) -> None: ...


class MemoryTemplateStore:
    """Process-local store: used by the evaluation script and unit tests."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, int], tuple[int, str]] = {}
        self.states: dict[str, bytes] = {}

    def load_templates(self, parser: str) -> dict[int, tuple[int, str]]:
        return {cid: row for (p, cid), row in self.rows.items() if p == parser}

    def upsert_template(self, parser: str, cluster_id: int, text: str) -> int:
        existing = self.rows.get((parser, cluster_id))
        tid = existing[0] if existing else len(self.rows) + 1
        self.rows[(parser, cluster_id)] = (tid, text)
        return tid

    def load_state(self, parser: str) -> bytes | None:
        return self.states.get(parser)

    def save_state(self, parser: str, state: bytes) -> None:
        self.states[parser] = state


def extract_params(template: str, line: str) -> list[str]:
    """Values at the positions where the template has a placeholder (same token count only)."""
    t_tokens, l_tokens = template.split(), line.split()
    if len(t_tokens) != len(l_tokens):
        return []
    return [lt for tt, lt in zip(t_tokens, l_tokens, strict=True) if "<" in tt and lt != tt]


class LogParser(ABC):
    """What the pipeline sees. Implementations provide _learn, _dump and _restore."""

    name: str

    def __init__(self, store: TemplateStore | None = None) -> None:
        self.store: TemplateStore = store or MemoryTemplateStore()
        state = self.store.load_state(self.name)
        if state is not None:
            self._restore(state)
        # cluster_id -> (template_id, text currently stored)
        self._known: dict[int, tuple[int, str]] = self.store.load_templates(self.name)
        self._dirty = False

    def parse(self, line: str) -> ParsedLine:
        cluster_id, template = self._learn(line)
        known = self._known.get(cluster_id)
        if known is None or known[1] != template:
            template_id = self.store.upsert_template(self.name, cluster_id, template)
            self._known[cluster_id] = (template_id, template)
            self._dirty = True
        else:
            template_id = known[0]
        return ParsedLine(template_id, template, extract_params(template, line))

    def checkpoint(self) -> None:
        """Persist the parser state if anything changed since the last checkpoint."""
        if self._dirty:
            self.store.save_state(self.name, self._dump())
            self._dirty = False

    @abstractmethod
    def _learn(self, line: str) -> tuple[int, str]:
        """Add the line to the model; return (cluster_id, current template text)."""

    @abstractmethod
    def _dump(self) -> bytes: ...

    @abstractmethod
    def _restore(self, state: bytes) -> None: ...


class Drain3Parser(LogParser):
    """Reference implementation: drain3 (https://github.com/logpai/Drain3), defaults sim_th=0.4,
    depth=4, with the shared masks from app/ml/masking.py."""

    name = "drain3"

    def __init__(
        self, store: TemplateStore | None = None, sim_th: float = 0.4, depth: int = 4
    ) -> None:
        self.sim_th, self.depth = sim_th, depth
        self.miner = self._new_miner(None)
        super().__init__(store)

    def _config(self):  # type: ignore[no-untyped-def]
        from drain3.masking import MaskingInstruction
        from drain3.template_miner_config import TemplateMinerConfig

        config = TemplateMinerConfig()
        config.drain_sim_th = self.sim_th
        config.drain_depth = self.depth
        config.snapshot_compress_state = False
        config.masking_instructions = [MaskingInstruction(rx, name) for name, rx in MASKS]
        return config

    def _new_miner(self, state: bytes | None):  # type: ignore[no-untyped-def]
        from drain3 import TemplateMiner
        from drain3.persistence_handler import PersistenceHandler

        class _OneShot(PersistenceHandler):
            """Hands drain3 a saved snapshot once, using drain3's own loading code."""

            def __init__(self, blob: bytes | None) -> None:
                self.blob = blob

            def save_state(self, state: bytes) -> None:  # we checkpoint explicitly instead
                pass

            def load_state(self) -> bytes | None:
                return self.blob

        miner = TemplateMiner(persistence_handler=_OneShot(state), config=self._config())
        miner.persistence_handler = None  # stop drain3 from snapshotting on every change
        return miner

    def _learn(self, line: str) -> tuple[int, str]:
        result = self.miner.add_log_message(line)
        return int(result["cluster_id"]), str(result["template_mined"])

    def _dump(self) -> bytes:
        import jsonpickle

        return jsonpickle.dumps(self.miner.drain, keys=True).encode("utf-8")

    def _restore(self, state: bytes) -> None:
        self.miner = self._new_miner(state)


class OwnParser(LogParser):
    """The student's SimpleDrain (D1) behind the same interface. Its internals are not touched."""

    name = "own"

    def __init__(self, store: TemplateStore | None = None, **kwargs: object) -> None:
        from app.ml import simple_drain

        if not simple_drain.IMPLEMENTED:
            raise NotImplementedError(
                "PARSER=own needs app/ml/simple_drain.py (task D1, student). Use PARSER=drain3."
            )
        self.drain = simple_drain.SimpleDrain(**kwargs)  # type: ignore[arg-type]
        super().__init__(store)

    def _learn(self, line: str) -> tuple[int, str]:
        cluster_id, template = self.drain.add(line)
        return int(cluster_id), str(template)

    def _dump(self) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            self.drain.save(path)
            return path.read_bytes()

    def _restore(self, state: bytes) -> None:
        from app.ml.simple_drain import SimpleDrain

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_bytes(state)
            self.drain = SimpleDrain.load(path)


PARSERS: dict[str, type[LogParser]] = {"drain3": Drain3Parser, "own": OwnParser}


def get_parser(name: str, store: TemplateStore | None = None) -> LogParser:
    """Factory used by the pipeline: get_parser(settings.parser, PostgresTemplateStore(...))."""
    try:
        return PARSERS[name](store)
    except KeyError:
        raise ValueError(f"unknown parser {name!r}; choose one of {sorted(PARSERS)}") from None
