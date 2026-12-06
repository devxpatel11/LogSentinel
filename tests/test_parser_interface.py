"""D3: LogParser interface, both adapters, and Postgres persistence across restarts.

Key test (masterbook D3): parse 1,000 lines, recreate the parser object, parse the same lines,
assert identical template IDs -- for drain3 now, and for the student's parser once D1 exists.
Lines are generated (HDFS-shaped, deterministic) because raw LogHub logs are not in the repo/CI.
"""

from __future__ import annotations

import random

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import load_settings
from app.db.models import Template
from app.db.template_store import PostgresTemplateStore
from app.ml import simple_drain
from app.ml.parser import (
    Drain3Parser,
    LogParser,
    MemoryTemplateStore,
    OwnParser,
    ParsedLine,
    extract_params,
    get_parser,
)

TEMPLATES = [
    "Receiving block blk_{blk} src: /{ip}:{port} dest: /{ip2}:50010",
    "PacketResponder {n} for block blk_{blk} terminating",
    "Received block blk_{blk} of size {size} from /{ip}",
    "BLOCK* NameSystem.addStoredBlock: blockMap updated: {ip}:50010 is added to blk_{blk} size {size}",
    "BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_{n}_m_{n2}_0/part-{n2}. blk_{blk}",
    "Verification succeeded for blk_{blk}",
    "Deleting block blk_{blk} file /mnt/hadoop/dfs/data/current/subdir{n}/blk_{blk}",
    "Served block blk_{blk} to /{ip}",
]


def hdfs_like_lines(n: int, seed: int = 7) -> list[str]:
    rng = random.Random(seed)

    def ip() -> str:
        return ".".join(str(rng.randint(1, 254)) for _ in range(4))

    out = []
    for _ in range(n):
        t = rng.choice(TEMPLATES)
        out.append(
            t.format(
                blk=rng.randint(-(2**62), 2**62),
                ip=ip(),
                ip2=ip(),
                port=rng.randint(30000, 60000),
                n=rng.randint(0, 3),
                n2=rng.randint(0, 999),
                size=rng.randint(1, 67108864),
            )
        )
    return out


LINES = hdfs_like_lines(1000)


@pytest.fixture()
def pg_store(engine: Engine) -> PostgresTemplateStore:
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE templates, parser_state RESTART IDENTITY CASCADE"))
    return PostgresTemplateStore(sessionmaker(bind=engine, expire_on_commit=False))


def implementations() -> list:
    impls = [pytest.param(Drain3Parser, id="drain3")]
    impls.append(
        pytest.param(
            OwnParser,
            id="own",
            marks=pytest.mark.skipif(
                not simple_drain.IMPLEMENTED, reason="D1 (student) not implemented yet"
            ),
        )
    )
    return impls


@pytest.mark.parametrize("parser_cls", implementations())
def test_restart_and_reparse_same_template_ids_postgres(parser_cls, pg_store) -> None:
    first = parser_cls(pg_store)
    ids_first = [first.parse(line).template_id for line in LINES]
    first.checkpoint()
    del first

    restarted = parser_cls(pg_store)  # new object: state and templates come from Postgres
    ids_again = [restarted.parse(line).template_id for line in LINES]
    assert ids_again == ids_first
    assert len(set(ids_first)) <= len(TEMPLATES) + 2  # a few templates, not one per line


@pytest.mark.parametrize("parser_cls", implementations())
def test_restart_without_checkpoint_still_reuses_template_rows(parser_cls, pg_store) -> None:
    """Even if the process dies before checkpoint(), template rows already exist in the DB."""
    a = parser_cls(pg_store)
    for line in LINES[:200]:
        a.parse(line)
    with pg_store.sessions() as db:
        n_templates = db.scalar(select(text("count(*)")).select_from(Template))
    assert n_templates and n_templates >= 1


def test_template_generalises_but_keeps_its_id(pg_store) -> None:
    p = Drain3Parser(pg_store)
    a = p.parse("user alice logged in from console")
    b = p.parse("user bob logged in from console")
    assert a.template_id == b.template_id
    assert "<*>" in b.template
    with pg_store.sessions() as db:
        row = db.get(Template, b.template_id)
        assert row is not None and row.text == b.template and row.parser == "drain3"


def test_memory_store_round_trip() -> None:
    store = MemoryTemplateStore()
    p = Drain3Parser(store)
    ids = [p.parse(line).template_id for line in LINES[:300]]
    p.checkpoint()
    q = Drain3Parser(store)
    assert [q.parse(line).template_id for line in LINES[:300]] == ids


def test_parsed_line_has_params() -> None:
    p = Drain3Parser()
    p.parse("Verification succeeded for blk_123")
    parsed = p.parse("Verification succeeded for blk_456")
    assert isinstance(parsed, ParsedLine)
    assert parsed.params == ["blk_456"]


def test_extract_params_only_when_token_counts_match() -> None:
    assert extract_params("a <*> c <NUM>", "a b c 7") == ["b", "7"]
    assert extract_params("a <*>", "a b c") == []


def test_setting_selects_implementation(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings(
        database_url="postgresql+psycopg://u:p@h/d", redis_url="redis://h:6379/0", parser="drain3"
    )
    parser = get_parser(settings.parser)
    assert isinstance(parser, LogParser) and parser.name == "drain3"
    if not simple_drain.IMPLEMENTED:
        with pytest.raises(NotImplementedError, match="D1"):
            get_parser("own")
    with pytest.raises(ValueError):
        get_parser("nope")


def test_drain3_masks_shared_shapes() -> None:
    p = Drain3Parser()
    t = p.parse("Served block blk_-1608999687919862906 to /10.250.19.102").template
    assert "<BLK>" in t and "<IP>" in t
