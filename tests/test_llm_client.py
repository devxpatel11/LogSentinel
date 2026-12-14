"""LLM client tests with a mocked LiteLLM (J2). No Ollama needed.

| #   | Scenario                                          | Expected                                     |
|-----|---------------------------------------------------|----------------------------------------------|
| L01 | valid JSON for the schema                         | parsed object; 1 attempt                     |
| L02 | timeout, timeout, success                         | object; 3 attempts; retries only transport   |
| L03 | timeout three times                               | LLMUnavailable after 3 attempts (1 + 2)      |
| L04 | connection refused (Ollama stopped)               | LLMUnavailable, not a hang                   |
| L05 | invalid JSON                                      | LLMOutputError with the raw text; no retry   |
| L06 | JSON that violates the schema (extra field)       | LLMOutputError                               |
| L07 | bad request (unknown model)                       | LLMBadRequest; no retry                      |
| L08 | request carries schema, num_ctx, keep_alive, seed | exactly the role's settings                  |
| L09 | Qwen3 <think> block before the JSON               | stripped, then parsed                        |
| L10 | one llm_calls row per call, ok and failed         | rows with tokens, attempts, error type       |
| L11 | models.yaml                                       | four roles; non-Ollama model rejected        |
| L12 | no schema                                         | plain text returned                          |
| L13 | prompt that cannot fit num_ctx (J4 truncation)    | LLMContextOverflow before any request; warn  |
|     | when it might not fit                             |                                              |
"""

from __future__ import annotations

from types import SimpleNamespace

import litellm
import pytest
from pydantic import BaseModel, ConfigDict

from app.llm import client
from app.llm.client import (
    LLMBadRequest,
    LLMContextOverflow,
    LLMOutputError,
    LLMUnavailable,
    call,
)
from app.llm.config import DEFAULT_PATH, load_models_config

REAL_UNLOAD = client.unload_model  # captured before the autouse fixture replaces it


class Ping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    word: str


def reply(content: str, pt: int = 11, ct: int = 5):  # type: ignore[no-untyped-def]
    msg = SimpleNamespace(content=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)],
                           usage=SimpleNamespace(prompt_tokens=pt, completion_tokens=ct))  # fmt: skip


class Fake:
    """A completion() stand-in that plays a script of replies / exceptions."""

    def __init__(self, *script):  # type: ignore[no-untyped-def]
        self.script = list(script)
        self.calls: list[dict] = []

    def __call__(self, **kw):  # type: ignore[no-untyped-def]
        self.calls.append(kw)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def timeout() -> Exception:
    return litellm.exceptions.Timeout("timed out", model="m", llm_provider="ollama")


MSG = [{"role": "user", "content": "say ok"}]


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client.time, "sleep", lambda s: None)


def test_l01_valid() -> None:
    f = Fake(reply('{"ok": true, "word": "hi"}'))
    out = call("scout", MSG, Ping, completion=f, sessions=None)
    assert out == Ping(ok=True, word="hi") and len(f.calls) == 1


def test_l02_retries_transport_errors() -> None:
    f = Fake(timeout(), timeout(), reply('{"ok": true, "word": "x"}'))
    assert call("scout", MSG, Ping, completion=f, sessions=None).ok
    assert len(f.calls) == 3


def test_l03_gives_up_after_two_retries() -> None:
    f = Fake(timeout(), timeout(), timeout(), reply("{}"))
    with pytest.raises(LLMUnavailable, match="after 3 attempts"):
        call("scout", MSG, Ping, completion=f, sessions=None)
    assert len(f.calls) == 3


def test_l04_connection_refused_is_typed() -> None:
    err = litellm.exceptions.APIConnectionError("refused", llm_provider="ollama", model="m")
    f = Fake(err, err, err)
    with pytest.raises(LLMUnavailable):
        call("detective", MSG, Ping, completion=f, sessions=None)


def test_l05_invalid_json_not_retried() -> None:
    f = Fake(reply("sure! here is it: {ok"))
    with pytest.raises(LLMOutputError) as e:
        call("judge", MSG, Ping, completion=f, sessions=None)
    assert e.value.raw.startswith("sure!") and len(f.calls) == 1


def test_l06_schema_violation() -> None:
    f = Fake(reply('{"ok": true, "word": "x", "category": "network"}'))
    with pytest.raises(LLMOutputError) as e:
        call("scout", MSG, Ping, completion=f, sessions=None)
    assert any("category" in str(err["loc"]) for err in e.value.errors)


def test_l07_bad_request_not_retried() -> None:
    err = litellm.exceptions.BadRequestError(
        "model 'nope' not found", model="m", llm_provider="ollama"
    )
    f = Fake(err, reply("{}"))
    with pytest.raises(LLMBadRequest):
        call("scout", MSG, Ping, completion=f, sessions=None)
    assert len(f.calls) == 1


def test_l08_request_carries_role_settings() -> None:
    cfg = load_models_config()
    f = Fake(reply('{"ok": true, "word": "x"}'))
    call("detective", MSG, Ping, completion=f, sessions=None, config=cfg)
    kw, role = f.calls[0], cfg.roles["detective"]
    assert kw["model"] == "ollama_chat/qwen3:8b" and kw["num_ctx"] == role.num_ctx
    assert kw["temperature"] == role.temperature and kw["max_tokens"] == role.max_tokens
    assert kw["keep_alive"] == role.keep_alive and kw["seed"] == 0 and kw["think"] is False
    assert kw["timeout"] == role.timeout_s and kw["api_base"] == cfg.api_base
    fmt = kw["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["schema"]["required"] == [
        "ok",
        "word",
    ]
    assert "tools" not in kw and "functions" not in kw  # never any tool calling


def test_l09_think_block_stripped() -> None:
    f = Fake(reply('<think>let me see</think>\n{"ok": false, "word": "y"}'))
    assert call("detective", MSG, Ping, completion=f, sessions=None) == Ping(ok=False, word="y")


def test_l10_one_llm_calls_row_per_call(api) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import select

    from app.db.models import LlmCall

    call("scout", MSG, Ping, completion=Fake(timeout(), reply('{"ok": true, "word": "a"}', 30, 7)),
         sessions=api.sessions)  # fmt: skip
    with pytest.raises(LLMOutputError):
        call("judge", MSG, Ping, completion=Fake(reply("nope")), sessions=api.sessions)
    with pytest.raises(LLMUnavailable):
        call("scribe", MSG, completion=Fake(timeout(), timeout(), timeout()), sessions=api.sessions)
    with api.sessions() as db:
        rows = db.scalars(select(LlmCall).order_by(LlmCall.id)).all()
    got = [(r.role, r.ok, r.attempts, r.error, r.prompt_tokens, r.completion_tokens) for r in rows]
    assert got == [
        ("scout", True, 2, None, 30, 7),
        ("judge", False, 1, "LLMOutputError", 11, 5),
        ("scribe", False, 3, "Timeout", 0, 0),
    ]
    assert all(r.model.startswith("ollama_chat/") and r.latency_ms >= 0 for r in rows)


def test_l11_models_yaml(tmp_path) -> None:  # type: ignore[no-untyped-def]
    cfg = load_models_config()
    assert set(cfg.roles) == {"scout", "detective", "judge", "scribe"}
    assert cfg.roles["scout"].temperature == 0 and cfg.roles["judge"].temperature == 0
    bad = tmp_path / "m.yaml"
    text = DEFAULT_PATH.read_text(encoding="utf-8")
    bad.write_text(text.replace("ollama_chat/llama3.2:3b", "openai/gpt-4o"), encoding="utf-8")
    with pytest.raises(ValueError):  # a hosted (paid) model can never be configured
        load_models_config(bad)


def test_l12_plain_text() -> None:
    assert call("scribe", MSG, completion=Fake(reply("# Report")), sessions=None) == "# Report"


def test_l13_context_overflow_refused_before_sending(caplog) -> None:  # type: ignore[no-untyped-def]
    cfg = load_models_config()
    room = cfg.roles["scout"].num_ctx - cfg.roles["scout"].max_tokens
    huge = [{"role": "user", "content": "x" * int(room * 6 + 600)}]  # > room even at 6 chars/token
    f = Fake(reply('{"ok": true, "word": "x"}'))
    with pytest.raises(LLMContextOverflow) as e:
        call("scout", huge, Ping, completion=f, sessions=None, config=cfg)
    assert isinstance(e.value, LLMBadRequest) and f.calls == []  # nothing was sent
    cpt = cfg.roles["scout"].chars_per_token
    maybe = [{"role": "user", "content": "x" * int(room * cpt + 120)}]  # might not fit: warn only
    with caplog.at_level("WARNING", logger="app.llm.client"):
        call("scout", maybe, Ping, completion=Fake(reply('{"ok": true, "word": "x"}')),
             sessions=None, config=cfg)  # fmt: skip
    assert "prompt may exceed num_ctx" in caplog.text


def test_l14_timeout_unloads_the_model_before_retrying(_no_model_unload) -> None:  # type: ignore[no-untyped-def]
    """Ollama keeps generating after the client gives up, so a timeout unloads the model (what
    `ollama stop` does) before the retry; a refused connection does not (nothing is running)."""
    f = Fake(timeout(), reply('{"ok": true, "word": "x"}'))
    assert call("scout", MSG, Ping, completion=f, sessions=None).ok
    assert [m for m, _ in _no_model_unload] == ["ollama_chat/llama3.2:3b"]
    err = litellm.exceptions.APIConnectionError("refused", llm_provider="ollama", model="m")
    with pytest.raises(LLMUnavailable):
        call("scout", MSG, Ping, completion=Fake(err, err, err), sessions=None)
    assert len(_no_model_unload) == 1


def test_l15_unload_request(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, dict]] = []
    import httpx

    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: sent.append((url, json)))
    REAL_UNLOAD("ollama_chat/qwen3:8b", "http://127.0.0.1:11434/")
    REAL_UNLOAD("openai/gpt-x", "http://127.0.0.1:11434")  # not Ollama: nothing sent
    assert sent == [("http://127.0.0.1:11434/api/generate", {"model": "qwen3:8b", "keep_alive": 0})]

    def boom(*a, **k):  # type: ignore[no-untyped-def]
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", boom)
    REAL_UNLOAD("ollama_chat/qwen3:8b", "http://127.0.0.1:9")  # errors are swallowed
