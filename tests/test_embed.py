"""Embedding client (L1) error handling, without Ollama (Week 15 P4, coverage gap: 32% before).

| #   | Scenario                               | Expected                                           |
|-----|----------------------------------------|----------------------------------------------------|
| E01 | Ollama answers 768-dim vectors         | task prefix sent per kind; vectors L2-normalised   |
| E02 | Ollama not running / HTTP 500          | EmbeddingError (the API turns it into 503)         |
| E03 | answer without "embeddings" key        | EmbeddingError                                     |
| E04 | wrong vector size (another model)      | EmbeddingError naming both sizes, nothing returned |
"""

from __future__ import annotations

import httpx
import pytest

from app.rag import embed as emb


class Reply:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status

    def raise_for_status(self):
        if self.status >= 400:
            req = httpx.Request("POST", "http://ollama/api/embed")
            raise httpx.HTTPStatusError("boom", request=req, response=httpx.Response(self.status))

    def json(self):
        return self.payload


def fake_post(reply, sent):
    def post(url, json, timeout):
        sent.append(json)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return post


@pytest.mark.parametrize("kind", ["document", "query"])
def test_e01_prefix_and_normalisation(monkeypatch, kind):
    sent: list[dict] = []
    vec = [3.0, 4.0] + [0.0] * (emb.DIM - 2)
    monkeypatch.setattr(emb.httpx, "post", fake_post(Reply({"embeddings": [vec]}), sent))
    (out,) = emb.embed(["disk full"], kind=kind)
    cfg = emb.get_models_config().embeddings
    prefix = cfg.prefix_document if kind == "document" else cfg.prefix_query
    assert sent[0]["input"] == [prefix + "disk full"] and sent[0]["model"] == cfg.model
    assert out[:2] == pytest.approx([0.6, 0.8]) and sum(x * x for x in out) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "reply", [httpx.ConnectError("connection refused"), Reply({}, status=500)], ids=["down", "500"]
)
def test_e02_ollama_unavailable(monkeypatch, reply):
    monkeypatch.setattr(emb.httpx, "post", fake_post(reply, []))
    with pytest.raises(emb.EmbeddingError, match="embedding failed"):
        emb.embed(["x"])


def test_e03_answer_without_embeddings(monkeypatch):
    monkeypatch.setattr(emb.httpx, "post", fake_post(Reply({"error": "model not found"}), []))
    with pytest.raises(emb.EmbeddingError, match="KeyError"):
        emb.embed(["x"])


def test_e04_wrong_dimension(monkeypatch):
    monkeypatch.setattr(emb.httpx, "post", fake_post(Reply({"embeddings": [[1.0] * 384]}), []))
    with pytest.raises(emb.EmbeddingError, match="expected 768 dimensions, got 384"):
        emb.embed(["x"])
