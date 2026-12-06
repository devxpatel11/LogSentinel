"""C4: the committed contract (docs/openapi.json, docs/API.md) must match the code."""

from __future__ import annotations

import json

from app.main import create_app
from tests.conftest import ROOT


def test_openapi_json_is_up_to_date() -> None:
    committed = json.loads((ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
    current = json.loads(json.dumps(create_app().openapi(), sort_keys=True))
    assert committed == current, "API changed: run  python scripts/export_openapi.py  and commit"


def test_every_v1_endpoint_documented_with_auth_and_errors() -> None:
    spec = create_app().openapi()
    api_md = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")
    for path, ops in spec["paths"].items():
        assert f"`{path}`" in api_md or f" {path}`" in api_md, f"{path} missing from docs/API.md"
        if path.startswith("/v1/"):
            for op in ops.values():
                assert op.get("security"), f"{path} has no security scheme"
                assert "401" in op["responses"] and "429" in op["responses"]


def test_sample_batch_is_valid_request() -> None:
    from app.api.ingest import IngestRequest

    body = json.loads((ROOT / "tests" / "data" / "batch_small.json").read_text(encoding="utf-8"))
    assert len(IngestRequest.model_validate(body).events) == 5
