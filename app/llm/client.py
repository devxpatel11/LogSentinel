"""The only way the application talks to an LLM (J2): ``call(role, messages, schema=None)``.

* Route: LiteLLM ``completion()`` with the role's ``ollama_chat/<tag>`` model from
  configs/models.yaml; ``api_base`` from ``OLLAMA_API_BASE`` (default http://localhost:11434).
* Structured output: a Pydantic model becomes a JSON schema. LiteLLM maps
  ``response_format={"type": "json_schema", ...}`` to Ollama's ``format`` field (VERIFIED in
  litellm/llms/ollama/chat/transformation.py, litellm 1.112.3), so Ollama constrains decoding to
  the schema; the reply is still validated here, because constrained decoding guarantees JSON
  shape, not our extra validators (line ids, lengths).
* Ollama-only options (``num_ctx``, ``keep_alive``, ``think``) are passed as extra keyword
  arguments; LiteLLM forwards ``num_ctx`` inside ``options`` and ``keep_alive``/``think`` at the
  top level of the request (same file, ``transform_request``).
* Reliability: a timeout per attempt and at most 2 retries for TRANSPORT errors only (timeout,
  connection refused, 5xx). An invalid or schema-violating answer is NOT retried here: the
  orchestrator decides (it appends the validation error to the next prompt, K2).
* Accounting: one ``llm_calls`` row per call (role, model, tokens, latency, ok, attempts, error
  type). A failure to write the row is logged and never hides the call's own result.
* Context guard (J4): Ollama SILENTLY drops the start of a prompt longer than ``num_ctx``
  (measured: 200 log lines at num_ctx 2048 kept 1,026 tokens; a code at the start was lost, the
  same code at the end was found). The start is where the system prompt is, so a prompt that
  certainly cannot fit is refused before sending (``LLMContextOverflow``), and one that might not
  fit (by the model's measured characters per token) is logged as a warning.
* Safety: no tools, no function calling, no code execution. The return value is data (a
  validated Pydantic object or a string); nothing here passes model output to a shell or SQL.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.config import ModelsConfig, Role, RoleConfig, get_models_config

log = logging.getLogger(__name__)
# LiteLLM downloads a model price list from GitHub when it is first imported; offline or behind a
# slow network that costs ~20 s per attempt (seen in Week 12: Ollama-down fallback took 43 s).
# All models are local, so use the copy bundled with the package and make no outbound request.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
T = TypeVar("T", bound=BaseModel)
MAX_TRANSPORT_RETRIES = 2
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S)
MAX_CHARS_PER_TOKEN = 6.0  # J0: no text group needed more than 5.4 characters per token
# M2: the orchestrator sets the incident being analysed, so each llm_calls row is linked to it
current_incident: ContextVar[str | None] = ContextVar("current_incident", default=None)


class LLMError(Exception):
    """Base class: every failure of ``call`` is one of the subclasses below."""


class LLMUnavailable(LLMError):
    """Transport failure after all retries: Ollama down, unreachable, timed out or 5xx."""


class LLMBadRequest(LLMError):
    """The request itself is wrong (unknown model tag, bad parameter): retrying cannot help."""


class LLMContextOverflow(LLMBadRequest):
    """The prompt cannot fit in the role's num_ctx: Ollama would truncate it without telling."""


class LLMOutputError(LLMError):
    """The model answered, but not with valid JSON for the schema. ``raw`` keeps the answer."""

    def __init__(self, message: str, raw: str, errors: list[dict] | None = None) -> None:
        super().__init__(message)
        self.raw = raw
        self.errors = errors or []


def _transport_errors() -> tuple[type[BaseException], ...]:
    import litellm

    return (
        litellm.exceptions.Timeout,
        litellm.exceptions.APIConnectionError,
        litellm.exceptions.ServiceUnavailableError,
        litellm.exceptions.InternalServerError,
    )


def _is_timeout(exc: BaseException) -> bool:
    import litellm

    return isinstance(exc, (litellm.exceptions.Timeout, TimeoutError))


def unload_model(model: str, api_base: str) -> None:
    """Ask Ollama to unload ``model`` now (what ``ollama stop`` does: keep_alive 0).

    A client timeout does not cancel the generation inside Ollama (Week 9 run 2: one stalled call
    kept the model busy for an hour), so a retry would queue behind the stalled request. Best
    effort: any error is logged and ignored; the retry or the fallback proceeds either way.
    """
    if not model.startswith("ollama"):
        return
    name = model.split("/", 1)[-1]
    try:
        import httpx

        httpx.post(f"{api_base.rstrip('/')}/api/generate", json={"model": name, "keep_alive": 0},
                   timeout=5.0)  # fmt: skip
        log.warning("model unloaded after a timeout", extra={"fields": {"model": name}})
    except Exception as exc:
        log.warning("unload after timeout failed", extra={"fields": {"error": type(exc).__name__}})


def schema_format(schema: type[BaseModel]) -> dict:
    return {
        "type": "json_schema",
        "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
    }


def parse_output(content: str, schema: type[T]) -> T:
    """Strip any reasoning block, then validate. Raises LLMOutputError with the raw text."""
    text = THINK_BLOCK.sub("", content or "").strip()
    try:
        return schema.model_validate_json(text)
    except ValidationError as exc:
        errs = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise LLMOutputError(f"{schema.__name__}: {json.dumps(errs)[:400]}", content, errs) from exc


def _record(sessions, role: str, model: str, usage: dict, ms: float, ok: bool, attempts: int,
            error: str | None) -> None:  # fmt: skip
    if sessions is None:
        return
    try:
        from app.db.models import LlmCall

        with sessions() as db:
            db.add(LlmCall(role=role, model=model, prompt_tokens=usage.get("prompt_tokens", 0),
                           completion_tokens=usage.get("completion_tokens", 0),
                           latency_ms=int(ms), ok=ok, attempts=attempts, error=error,
                           incident_id=current_incident.get()))  # fmt: skip
            db.commit()
    except Exception as exc:  # accounting must never mask the call's own outcome
        log.warning("llm_calls row not written", extra={"fields": {"error": type(exc).__name__}})


def check_context(messages: list[dict[str, str]], cfg: RoleConfig, role: str) -> None:
    """Refuse a prompt that certainly overflows num_ctx; warn when it might.

    Lower bound on tokens: characters / 6 (no measured text was cheaper). Likely maximum:
    characters / the role's ``chars_per_token`` (this model's lowest J0 average on log text;
    the full SCOUT prompt measured 2.51 for Llama against 2.18 configured). Room = num_ctx
    minus the output cap.
    """
    text = "".join(m.get("content") or "" for m in messages)
    room = cfg.num_ctx - cfg.max_tokens
    if len(text) / MAX_CHARS_PER_TOKEN > room:
        raise LLMContextOverflow(
            f"{role}: prompt of {len(text)} characters is at least "
            f"{len(text) / MAX_CHARS_PER_TOKEN:.0f} tokens; num_ctx {cfg.num_ctx} leaves {room}"
        )
    if len(text) / cfg.chars_per_token > room:
        log.warning("prompt may exceed num_ctx", extra={"fields": {
            "role": role, "chars": len(text), "num_ctx": cfg.num_ctx}})  # fmt: skip


def request_kwargs(cfg: RoleConfig, api_base: str) -> dict[str, Any]:
    kw: dict[str, Any] = {
        "model": cfg.model,
        "api_base": api_base,
        "temperature": cfg.temperature,
        "top_p": cfg.top_p,
        "max_tokens": cfg.max_tokens,
        "timeout": cfg.timeout_s,
        "num_ctx": cfg.num_ctx,  # Ollama option (forwarded by LiteLLM)
        "keep_alive": cfg.keep_alive,
    }
    if cfg.seed is not None:
        kw["seed"] = cfg.seed
    if cfg.think is not None:
        kw["think"] = cfg.think
    return kw


def call(
    role: Role,
    messages: list[dict[str, str]],
    schema: type[T] | None = None,
    *,
    config: ModelsConfig | None = None,
    completion: Callable[..., Any] | None = None,
    sessions: Any = "default",
    overrides: dict[str, Any] | None = None,
) -> T | str:
    """Send ``messages`` to the model of ``role``; return a validated object (or text).

    ``completion`` defaults to ``litellm.completion`` (tests inject a fake); ``sessions`` is a
    SQLAlchemy sessionmaker for the llm_calls row ("default" = the app's, None = do not record);
    ``overrides`` replaces per-call settings (benchmarks: temperature, num_ctx).
    """
    cfg = (config or get_models_config()).roles[role]
    if overrides:
        cfg = cfg.model_copy(update=overrides)
    if completion is None:
        import litellm

        completion = litellm.completion
    if sessions == "default":
        try:
            from app.db.session import get_sessionmaker

            sessions = get_sessionmaker()
        except Exception:  # no DATABASE_URL (e.g. a laptop script): call still works
            sessions = None
    api_base = (config or get_models_config()).api_base
    kw = request_kwargs(cfg, api_base)
    if schema is not None:
        kw["response_format"] = schema_format(schema)

    transport = (*_transport_errors(), TimeoutError, ConnectionError)
    started = time.perf_counter()
    attempts, usage, error = 0, {}, None
    try:
        try:
            check_context(messages, cfg, role)
        except LLMContextOverflow:
            error = "LLMContextOverflow"
            raise
        while True:
            attempts += 1
            try:
                resp = completion(messages=messages, **kw)
                break
            except LLMError:
                raise
            except Exception as exc:
                if not isinstance(exc, transport):
                    error = type(exc).__name__
                    raise LLMBadRequest(f"{role}: {type(exc).__name__}: {str(exc)[:300]}") from exc
                if _is_timeout(exc):
                    unload_model(cfg.model, api_base)  # free the model before retrying
                if attempts > MAX_TRANSPORT_RETRIES:
                    error = type(exc).__name__
                    raise LLMUnavailable(
                        f"{role}: {type(exc).__name__} after {attempts} attempts: {str(exc)[:200]}"
                    ) from exc
                time.sleep(min(2.0, 0.5 * attempts))
        u = getattr(resp, "usage", None)
        if u is not None:
            usage = {"prompt_tokens": getattr(u, "prompt_tokens", 0) or 0,
                     "completion_tokens": getattr(u, "completion_tokens", 0) or 0}  # fmt: skip
        content = resp.choices[0].message.content or ""
        if schema is None:
            return content
        try:
            return parse_output(content, schema)
        except LLMOutputError:
            error = "LLMOutputError"
            raise
    finally:
        ms = (time.perf_counter() - started) * 1000
        _record(sessions, role, cfg.model, usage, ms, error is None, attempts, error)
