"""scripts/register_models.py (Week 16): register exported artefacts from MODEL_DIR, idempotently."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import register_models  # noqa: E402


@pytest.fixture()
def registry(tmp_path):
    folder = tmp_path / "logreg" / "1"
    folder.mkdir(parents=True)
    (folder / "model.bin").write_bytes(b"not a real model")
    (folder / "meta.json").write_text(json.dumps({"data_hash": "abc", "metrics": {"f1": 0.99}}))
    return tmp_path


def test_registers_with_checksum_and_is_idempotent(clean_db, registry, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setattr("app.db.session.get_sessionmaker", lambda: sessionmaker(bind=clean_db))
    args = ["logreg:1", "--activate", "--model-dir", str(registry)]
    assert register_models.main(args) == 0
    assert register_models.main(args) == 0  # second run: skipped, still one row
    with clean_db.connect() as conn:
        rows = conn.execute(text("SELECT name, version, path, artefact_sha256, active "
                                 "FROM model_versions")).all()  # fmt: skip
    assert len(rows) == 1
    name, version, path, sha, active = rows[0]
    assert (name, version, path, active) == ("logreg", 1, "logreg/1", True)
    assert sha == hashlib.sha256(b"not a real model").hexdigest()


def test_missing_artefact_fails_without_writing(clean_db, registry, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setattr("app.db.session.get_sessionmaker", lambda: sessionmaker(bind=clean_db))
    assert register_models.main(["lstm:1", "--model-dir", str(registry)]) == 1
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM model_versions")).scalar() == 0


def test_bad_spec_is_rejected():
    with pytest.raises(SystemExit):
        register_models.main(["logreg"])
