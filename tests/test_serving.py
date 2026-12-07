"""I2: model versions, the worker's featuriser and the scoring task.

| ID  | Case                                                      | Expected                                   |
|-----|-----------------------------------------------------------|--------------------------------------------|
| S01 | HDFS / BGL / generic line split                           | header stripped exactly like offline        |
| S02 | template matcher                                          | exact, wildcard, most specific, UNK         |
| S03 | artefact outside MODEL_DIR or wrong checksum              | ArtefactError, nothing loaded               |
| S04 | worker parses the message, links events to sessions       | no header in templates; 2 links for 2 blocks|
| S05 | ingest -> parse -> score                                  | one row per (session, active version)       |
| S06 | scoring twice                                             | identical scores, no extra rows             |
| S07 | switch the active version                                 | next batch uses v2 only; cache reloads once |
| S08 | no active model                                           | status no_active_model, no rows             |
| S09 | a smaller (older) session never overwrites a larger score | n_events guard holds                        |
| S10 | real RQ worker: process_batch enqueues score_sessions     | anomaly_scores rows after one burst         |
| S11 | REAL models on real HDFS blocks (skipped without data)    | online score == offline score; anomalies flagged |
| S12 | two active versions of one name                           | refused by the partial unique index         |
| S13 | artefact saved with another scikit-learn version          | ArtefactError before unpickling             |
| S14 | batch parsed but its scoring job was lost                 | rescore --missing finds it, then not again  |
| S15 | worker parent preloads the active models (I3 fix)         | scoring loads nothing new; new version seen |
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import AnomalyScore, ModelVersion, SessionEvent, Template
from app.ml.logformat import split_line
from app.ml.registry import activate_version, flagged_sessions, register
from app.ml.serving import ArtefactError, TemplateMatcher, file_sha256, resolve_artefact
from app.workers import scoring
from app.workers.jobs import process_batch
from tests.api_fixtures import Api

ROOT = Path(__file__).resolve().parents[1]
TS = "2026-12-01T10:00:00Z"
VOCAB = [
    "Receiving block <BLK> src: /<IP>:<NUM> dest: /<IP>:<NUM>",
    "PacketResponder <NUM> for block <BLK> terminating",
    "writeBlock <BLK> received exception <*>",
]
NORMAL = [
    "081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_1 src: /10.0.0.1:5 dest: /10.0.0.2:6",
    "081109 203519 145 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_1 terminating",
]
FAULTY = [
    "081109 203520 147 INFO dfs.DataNode$DataXceiver: Receiving block blk_2 src: /10.0.0.1:5 dest: /10.0.0.2:6",
    "081109 203521 149 INFO dfs.DataNode$DataXceiver: writeBlock blk_2 received exception java.io.IOException",
]


@pytest.fixture(autouse=True)
def _fresh_caches():
    from app.workers import jobs

    jobs.reset_parser_cache()
    scoring.reset_model_cache()
    yield
    scoring.reset_model_cache()


# ---- S01-S03: pure functions -------------------------------------------------------------------
def test_s01_split_line_matches_offline() -> None:
    from app.ml.sessions import hdfs_split

    m = split_line(NORMAL[1])
    assert m.fmt == "hdfs" and m.content == hdfs_split(NORMAL[1])[1]
    assert m.content.startswith("PacketResponder 1") and m.session_keys == ("blk_1",)
    bgl = "- 1117838570 2005.06.03 R02-M1 2005-06-03-15.42.50.675872 R02-M1 RAS KERNEL INFO ok done"
    assert split_line(bgl).fmt == "bgl" and split_line(bgl).content == "ok done"
    assert split_line("Delete blk_1 and blk_-2 now").session_keys == ("blk_1", "blk_-2")
    assert split_line("plain text").fmt == "generic"


def test_s02_template_matcher() -> None:
    m = TemplateMatcher(VOCAB + ["writeBlock <BLK> received exception java.io.IOException"])
    assert m.column("Receiving block blk_9 src: /1.2.3.4:50 dest: /1.2.3.5:60") == 1
    assert m.column("writeBlock blk_9 received exception java.net.Timeout") == 3  # wildcard
    assert m.column("writeBlock blk_9 received exception java.io.IOException") == 4  # specific
    assert m.column("something never seen before") == 0  # UNK
    assert m.column("PacketResponder 2 for block blk_7 terminating") == 2


def test_s03_artefact_checks(tmp_path: Path) -> None:
    art = tmp_path / "m" / "1"
    art.mkdir(parents=True)
    (art / "model.bin").write_bytes(b"weights")
    good = file_sha256(art / "model.bin")
    assert resolve_artefact(tmp_path, "m/1", good) == art.resolve()
    with pytest.raises(ArtefactError, match="checksum"):
        resolve_artefact(tmp_path, "m/1", "0" * 64)
    with pytest.raises(ArtefactError, match="escapes"):
        resolve_artefact(tmp_path / "m", "../../etc", good)


# ---- helpers for the DB tests ------------------------------------------------------------------
def make_logreg(model_dir: Path, version: int, flip: bool = False) -> str:
    """Tiny logistic regression: the 'exception' template (column 3) means anomalous."""
    import joblib
    from sklearn.linear_model import LogisticRegression

    x = np.array([[0, 1, 1, 0], [0, 1, 0, 0], [0, 1, 1, 1], [0, 1, 0, 1]] * 5, dtype=float)
    y = np.array([0, 0, 1, 1] * 5)
    if flip:
        y = 1 - y
    out = model_dir / "logreg" / str(version)
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(LogisticRegression().fit(x, y), out / "model.bin")
    meta = {"kind": "logreg", "threshold": 0.5, "vocabulary": VOCAB}
    (out / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return file_sha256(out / "model.bin")


def add_version(api: Api, model_dir: Path, version: int, activate: bool, flip: bool = False):
    sha = make_logreg(model_dir, version, flip)
    with api.sessions() as db:
        register(db, name="logreg", version=version, path=f"logreg/{version}",
                 artefact_sha256=sha, data_hash="test", metrics={}, activate=activate)  # fmt: skip
        db.commit()


def ingest(api: Api, key: str, idem: str, lines: list[str]) -> str:
    body = {"source": "hdfs", "idempotency_key": idem,
            "events": [{"ts": TS, "line": ln} for ln in lines]}  # fmt: skip
    resp = api.client.post("/v1/ingest", json=body, headers={"X-API-Key": key})
    assert resp.status_code == 202, resp.text
    return resp.json()["batch_id"]


def rows(api: Api) -> list[AnomalyScore]:
    with api.sessions() as db:
        return list(db.scalars(select(AnomalyScore).order_by(AnomalyScore.session_key)))


@pytest.fixture()
def key(api: Api) -> str:
    return api.make_key()[1]


def test_s13_refuses_other_sklearn_version(tmp_path: Path) -> None:
    import sklearn

    from app.ml.serving import load_artefact

    make_logreg(tmp_path, 1)
    art = tmp_path / "logreg" / "1"
    meta = json.loads((art / "meta.json").read_text(encoding="utf-8"))
    meta["libraries"] = {"scikit-learn": sklearn.__version__}
    (art / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert load_artefact(art, "logreg", 1, 1).kind == "logreg"  # same version: loads
    meta["libraries"] = {"scikit-learn": "0.0.1"}
    (art / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ArtefactError, match="scikit-learn 0.0.1"):
        load_artefact(art, "logreg", 1, 1)


# ---- S04-S09, S12: worker + registry against Postgres ------------------------------------------
def test_s04_worker_parses_message_and_links_sessions(api: Api, key: str) -> None:
    bid = ingest(api, key, "s04", NORMAL + ["081109 203522 150 INFO dfs.FSNamesystem: "
                                            "BLOCK* ask 10.0.0.1:5 to delete  blk_1 blk_2"])  # fmt: skip
    process_batch(bid, sessions=api.sessions)
    with api.sessions() as db:
        texts = db.scalars(select(Template.text)).all()
        links = db.execute(select(SessionEvent.session_key, SessionEvent.event_id)).all()
    assert texts and not any(t.startswith("<NUM> <NUM>") or "INFO" in t for t in texts)
    assert sorted(k for k, _ in links) == ["blk_1", "blk_1", "blk_1", "blk_2"]


def test_s05_s06_score_rows_deterministic(api: Api, key: str, tmp_path: Path) -> None:
    add_version(api, tmp_path, 1, activate=True)
    bid = ingest(api, key, "s05", NORMAL + FAULTY)
    process_batch(bid, sessions=api.sessions)
    r1 = scoring.score_sessions(bid, sessions=api.sessions, model_dir=tmp_path)
    assert r1["status"] == "scored" and r1["sessions"] == 2
    first = {
        (r.session_key, r.model_version_id): (r.score, r.decision, r.n_events) for r in rows(api)
    }
    assert first[("blk_1", 1)][1] is False and first[("blk_2", 1)][1] is True
    assert first[("blk_1", 1)][2] == 2
    scoring.score_sessions(bid, sessions=api.sessions, model_dir=tmp_path)
    second = {
        (r.session_key, r.model_version_id): (r.score, r.decision, r.n_events) for r in rows(api)
    }
    assert second == first and len(rows(api)) == 2
    with api.sessions() as db:  # only the decision model's flags count
        assert [k for k, _, _ in flagged_sessions(db)] == ["blk_2"]
        assert flagged_sessions(db, model="lstm") == []


def test_s07_switch_active_version(api: Api, key: str, tmp_path: Path) -> None:
    add_version(api, tmp_path, 1, activate=True)
    add_version(api, tmp_path, 2, activate=False, flip=True)
    b1 = ingest(api, key, "s07a", NORMAL)
    process_batch(b1, sessions=api.sessions)
    scoring.score_sessions(b1, sessions=api.sessions, model_dir=tmp_path)
    cache = scoring.model_cache(tmp_path)
    scoring.score_sessions(b1, sessions=api.sessions, model_dir=tmp_path)
    assert cache.loads == 1  # second job reused the cached model
    with api.sessions() as db:
        activate_version(db, "logreg", 2)
        db.commit()
        v2 = db.scalar(select(ModelVersion.id).where(ModelVersion.version == 2))
    b2 = ingest(api, key, "s07b", FAULTY)
    process_batch(b2, sessions=api.sessions)
    scoring.score_sessions(b2, sessions=api.sessions, model_dir=tmp_path)
    assert cache.loads == 2
    new = [r for r in rows(api) if r.batch_id == uuid.UUID(b2)]
    assert new and all(r.model_version_id == v2 for r in new)  # the inactive v1 was not used
    assert new[0].decision is False  # v2 is the flipped model: proves v2 really scored


def test_s08_no_active_model(api: Api, key: str, tmp_path: Path) -> None:
    add_version(api, tmp_path, 1, activate=False)
    bid = ingest(api, key, "s08", NORMAL)
    process_batch(bid, sessions=api.sessions)
    assert scoring.score_sessions(bid, sessions=api.sessions, model_dir=tmp_path)["status"] == (
        "no_active_model"
    )
    assert rows(api) == []


def test_s09_fewer_events_never_overwrite(api: Api, key: str, tmp_path: Path) -> None:
    add_version(api, tmp_path, 1, activate=True)
    b1 = ingest(api, key, "s09a", FAULTY[:1])
    b2 = ingest(api, key, "s09b", FAULTY[1:])
    process_batch(b1, sessions=api.sessions)
    process_batch(b2, sessions=api.sessions)
    scoring.score_sessions(b2, sessions=api.sessions, model_dir=tmp_path)  # sees 2 events
    with api.sessions() as db:  # simulate a late job that only saw the first event
        db.execute(
            AnomalyScore.__table__.update().values(n_events=5)
        )  # pretend the stored score covers more events than any rerun
        db.commit()
    scoring.score_sessions(b1, sessions=api.sessions, model_dir=tmp_path)
    assert rows(api)[0].n_events == 5  # not overwritten by a 2-event rescore


def test_s12_one_active_version_per_name(api: Api, tmp_path: Path) -> None:
    add_version(api, tmp_path, 1, activate=True)
    add_version(api, tmp_path, 2, activate=False)
    with api.sessions() as db, pytest.raises(IntegrityError):
        db.execute(ModelVersion.__table__.update().values(active=True))
        db.commit()


def test_s14_rescore_finds_unscored_batches(api: Api, key: str, tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("rescore", ROOT / "scripts" / "rescore.py")
    rescore = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(rescore)  # type: ignore[union-attr]
    add_version(api, tmp_path, 1, activate=True)
    b1, b2 = ingest(api, key, "s14a", NORMAL), ingest(api, key, "s14b", FAULTY)
    process_batch(b1, sessions=api.sessions)
    process_batch(b2, sessions=api.sessions)
    scoring.score_sessions(b1, sessions=api.sessions, model_dir=tmp_path)  # b2's job was "lost"
    with api.sessions() as db:
        assert [str(b) for b in rescore.batches_to_score(db, missing_only=True)] == [b2]
        assert len(rescore.batches_to_score(db, missing_only=False)) == 2
    scoring.score_sessions(b2, sessions=api.sessions, model_dir=tmp_path)
    with api.sessions() as db:
        assert rescore.batches_to_score(db, missing_only=True) == []


def test_s15_preload_models(api: Api, key: str, tmp_path: Path) -> None:
    add_version(api, tmp_path, 1, activate=True)
    assert scoring.preload_models(api.sessions, tmp_path) == ["logreg v1"]
    cache = scoring.model_cache(tmp_path)
    assert cache.loads == 1
    bid = ingest(api, key, "s15", NORMAL)
    process_batch(bid, sessions=api.sessions)
    scoring.score_sessions(bid, sessions=api.sessions, model_dir=tmp_path)
    assert cache.loads == 1  # the job used the preloaded model
    add_version(api, tmp_path, 2, activate=False)
    with api.sessions() as db:
        activate_version(db, "logreg", 2)
        db.commit()
    assert scoring.preload_models(api.sessions, tmp_path) == ["logreg v2"]
    assert cache.loads == 2


# ---- S10: the RQ chain -------------------------------------------------------------------------
@pytest.mark.scoring_chain
def test_s10_rq_worker_runs_parse_then_score(
    api: Api, key: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from rq import SimpleWorker
    from rq.timeouts import TimerDeathPenalty

    from app.workers import jobs

    add_version(api, tmp_path, 1, activate=True)
    real_parse, real_score = jobs.process_batch, scoring.score_sessions
    monkeypatch.setattr(jobs, "process_batch", lambda b: real_parse(b, sessions=api.sessions))
    monkeypatch.setattr(
        scoring,
        "score_sessions",
        lambda b: real_score(b, sessions=api.sessions, model_dir=tmp_path),
    )
    bid = ingest(api, key, "s10", NORMAL + FAULTY)
    queue = api.app.state.batch_queue.queue
    worker = SimpleWorker([queue], connection=queue.connection)
    worker.death_penalty_class = TimerDeathPenalty
    worker.work(burst=True)
    assert {(r.session_key, r.decision) for r in rows(api)} == {("blk_1", False), ("blk_2", True)}
    assert all(r.batch_id == uuid.UUID(bid) for r in rows(api))


# ---- S11: real artefacts, real HDFS blocks -----------------------------------------------------
RAW = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"
LABELS = ROOT / "data" / "raw" / "HDFS_v1" / "preprocessed" / "anomaly_label.csv"
REAL = ROOT / "models" / "registry" / "logreg" / "1"


@pytest.mark.skipif(
    not (RAW.exists() and REAL.exists()), reason="needs LogHub HDFS + exported models"
)
def test_s11_real_models_flag_real_anomalous_blocks(api: Api, key: str) -> None:
    import csv
    import itertools

    labels = {r["BlockId"]: r["Label"] == "Anomaly" for r in csv.DictReader(LABELS.open())}
    lines: dict[str, list[str]] = {}
    with RAW.open(encoding="utf-8") as fh:
        for line in itertools.islice(fh, 600_000):
            for k in split_line(line).session_keys:
                lines.setdefault(k, []).append(line.rstrip("\n"))
    with np.load(ROOT / "data" / "processed" / "HDFS" / "sessions.npz") as z:
        full = dict(zip(z["keys"].tolist(), np.diff(z["offsets"]).tolist(), strict=True))
    complete = [k for k in lines if full.get(k) == len(lines[k])]  # every event is in the slice
    anomalous = [k for k in complete if labels.get(k)][:6]
    normal = [k for k in complete if labels.get(k) is False][:6]
    assert len(anomalous) == 6 and len(normal) == 6
    chosen = set(anomalous + normal)
    with RAW.open(encoding="utf-8") as fh:  # every line of the chosen blocks, in file order
        picked = [ln.rstrip("\n") for ln in itertools.islice(fh, 600_000)
                  if chosen & set(split_line(ln).session_keys)]  # fmt: skip
    model_dir = ROOT / "models" / "registry"
    with api.sessions() as db:
        for name in ("logreg", "lstm"):
            path = model_dir / name / "1"
            register(db, name=name, version=1, path=f"{name}/1",
                     artefact_sha256=file_sha256(path / "model.bin"), data_hash="x",
                     metrics={}, activate=True)  # fmt: skip
        db.commit()
    for i in range(0, len(picked), 1000):
        bid = ingest(api, key, f"s11-{i}", picked[i : i + 1000])
        process_batch(bid, sessions=api.sessions)
        scoring.score_sessions(bid, sessions=api.sessions, model_dir=model_dir)
    from app.ml.features import load_split
    from app.ml.serving import load_artefact

    train = load_split(ROOT / "data" / "processed" / "HDFS" / "features", "train")
    pos = {k: i for i, k in enumerate(train.keys.tolist())}
    idx = [pos[k] for k in anomalous + normal]  # these early blocks are all in the train split
    with api.sessions() as db:
        versions = {v.name: v.id for v in db.scalars(select(ModelVersion))}
    for name in ("logreg", "lstm"):
        model = load_artefact(model_dir / name / "1", name, 1, versions[name])
        if name == "logreg":
            offline = model.impl.predict_proba(train.x[idx])[:, 1]
        else:
            from app.ml.nn.lstm import score_sessions, to_lstm_ids

            sub = train.x[idx]  # sequences of the chosen sessions, concatenated
            seqs = [train.sequence(i) for i in idx]
            offs = np.concatenate([[0], np.cumsum([len(q) for q in seqs])])
            ev = to_lstm_ids(np.concatenate(seqs))
            offline = score_sessions(model.impl, ev, offs, int(model.meta["h"])).worst_rank
            assert sub.shape[0] == len(idx)
        online = {r.session_key: r.score for r in rows(api) if r.model_version_id == versions[name]}
        # offline/online parity: the worker computes exactly the training-time score
        assert np.allclose([online[k] for k in anomalous + normal], offline, atol=1e-9), name
    got = {r.session_key: r.decision for r in rows(api) if r.model_version_id == versions["logreg"]}
    assert all(got[k] for k in anomalous)  # every real anomalous block is flagged
