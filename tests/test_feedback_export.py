"""Feedback storage and export (O2; TESTER design, docs/FEEDBACK.md). Needs Postgres and Redis.

| # | case | expected |
|---|------|----------|
| F1 | valid label | stored (201) |
| F2 | unknown label | 422, nothing stored |
| F3 | note 500 / 501 characters | stored / 422 |
| F4 | same key answers the same hypothesis again | the row is UPDATED (200), review reset |
| F5 | export | only reviewed rows |
| F6 | export twice | byte-identical |
| F7 | export | no key material (no key id, hash or key name) |
| F8 | export with a small fetch batch | streams; same result as one batch |
| F9 | every exported line | validates against the export schema |
Rejection condition: any unreviewed row in the export, or two exports that differ.
"""

from __future__ import annotations

import io
import json

from sqlalchemy import func, update

from app.db.models import Feedback
from app.feedback_export import ExportRow, export, rows
from tests.test_incidents_api import add_incident

URL = "/v1/incidents/{}/feedback"


def setup(api):  # type: ignore[no-untyped-def]
    _, key = api.make_key(name="reviewer-secret-name")
    h = {"X-API-Key": key}
    for n in range(3):
        add_incident(api, f"inc-cccccccccc{n:02d}", 5 * n)
    return h, key


def review(api, label: str = "correct") -> None:  # type: ignore[no-untyped-def]
    with api.sessions() as db:
        db.execute(update(Feedback).values(reviewed_label=label, reviewed_at=func.now()))
        db.commit()


def dump(api, batch: int | None = None) -> str:  # type: ignore[no-untyped-def]
    buf = io.StringIO()
    with api.sessions() as db:
        if batch is None:
            export(db, buf)
        else:
            for r in rows(db, batch=batch):
                buf.write(
                    json.dumps(r.model_dump(mode="json"), sort_keys=True, ensure_ascii=False) + "\n"
                )
    return buf.getvalue()


def test_f1_f2_f3_labels_and_note_length(api):
    h, _ = setup(api)
    u = URL.format("inc-cccccccccc00")
    assert (
        api.client.post(u, json={"hypothesis_id": "H1", "label": "correct"}, headers=h).status_code
        == 201
    )
    assert (
        api.client.post(u, json={"hypothesis_id": "H2", "label": "wrong"}, headers=h).status_code
        == 422
    )
    assert api.count("feedback") == 1
    assert api.client.post(u, json={"hypothesis_id": "H2", "label": "unsure", "note": "a" * 500},
                           headers=h).status_code == 201  # fmt: skip
    assert api.client.post(u, json={"hypothesis_id": "H3", "label": "unsure", "note": "a" * 501},
                           headers=h).status_code == 422  # fmt: skip
    assert api.count("feedback") == 2


def test_f3b_empty_note_is_null_and_length_counts_characters(api):
    """O2 TESTER gaps: an empty or blank note is stored as NULL (as the web form does); the
    500 limit counts characters, so 500 emoji (2,000 UTF-8 bytes) are accepted, 501 are not."""
    h, _ = setup(api)
    u = URL.format("inc-cccccccccc00")
    r = api.client.post(
        u, json={"hypothesis_id": "H1", "label": "correct", "note": "  "}, headers=h
    )
    assert r.status_code == 201 and r.json()["note"] is None
    r = api.client.post(u, json={"hypothesis_id": "H2", "label": "unsure", "note": "\U0001f600" * 500},
                        headers=h)  # fmt: skip
    assert r.status_code == 201 and len(r.json()["note"]) == 500
    r = api.client.post(u, json={"hypothesis_id": "H3", "label": "unsure", "note": "\U0001f600" * 501},
                        headers=h)  # fmt: skip
    assert r.status_code == 422
    with api.sessions() as db:
        notes = {f.hypothesis_id: f.note for f in db.query(Feedback).all()}
    assert notes == {"H1": None, "H2": "\U0001f600" * 500}


def test_f4_repeat_updates_and_resets_review(api):
    h, _ = setup(api)
    u = URL.format("inc-cccccccccc00")
    api.client.post(u, json={"hypothesis_id": "H1", "label": "correct"}, headers=h)
    review(api)
    r = api.client.post(u, json={"hypothesis_id": "H1", "label": "incorrect"}, headers=h)
    assert r.status_code == 200 and r.json()["replaced_earlier"]
    with api.sessions() as db:
        fb = db.query(Feedback).one()
        assert fb.label == "incorrect" and fb.reviewed_label is None  # must be reviewed again


def test_f5_f6_f7_f9_export_reviewed_only_deterministic_no_keys(api):
    h, key = setup(api)
    for n in range(3):
        api.client.post(URL.format(f"inc-cccccccccc{n:02d}"),
                        json={"hypothesis_id": "H1", "label": "correct", "note": f"n{n}"}, headers=h)  # fmt: skip
    assert dump(api) == ""  # nothing reviewed yet
    with api.sessions() as db:  # review two of three
        db.execute(update(Feedback).where(Feedback.incident_id != "inc-cccccccccc02")
                   .values(reviewed_label="incorrect", reviewed_at=func.now()))  # fmt: skip
        db.commit()
    first, second = dump(api), dump(api)
    assert first == second
    lines = [json.loads(x) for x in first.splitlines()]
    assert [x["incident_id"] for x in lines] == ["inc-cccccccccc00", "inc-cccccccccc01"]
    assert all(x["label"] == "incorrect" and x["user_label"] == "correct" for x in lines)
    assert lines[0]["cited_lines"][0]["id"] == 2 and lines[0]["judge_verdict"] == "supported"
    for x in lines:
        ExportRow.model_validate(x)
    for secret in (key, "api_key", "key_hash", "reviewer-secret-name"):
        assert secret not in first


def test_f8_streaming_batches_give_the_same_export(api):
    h, _ = setup(api)
    for n in range(3):
        for hyp in ("H1", "H2", "H3"):
            api.client.post(URL.format(f"inc-cccccccccc{n:02d}"),
                            json={"hypothesis_id": hyp, "label": "unsure"}, headers=h)  # fmt: skip
    review(api, "unsure")
    assert dump(api, batch=2) == dump(api) and len(dump(api).splitlines()) == 9
