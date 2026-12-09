"""Smoke test of the four LLM roles through app/llm/client.py (J2).

    python scripts/llm_smoke.py                    # each role returns a valid structured reply
    python scripts/llm_smoke.py --down-check       # + Ollama unreachable -> typed error, no hang

Each role gets one tiny real log excerpt and must answer with the ``Smoke`` schema. The down
check points the client at a closed port (what a stopped Ollama looks like to a client) with a
5-second timeout and asserts ``LLMUnavailable`` arrives within the timeout budget
(3 attempts x 5 s + backoff). The J-CHECK also runs this with the Ollama app really stopped.
Exit 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

from app.llm.client import LLMError, LLMUnavailable, call  # noqa: E402
from app.llm.config import load_models_config  # noqa: E402

EXCERPT = (
    "081109 203633 147 INFO dfs.DataNode$DataXceiver: writeBlock blk_-3102267849859399193 "
    "received exception java.net.SocketTimeoutException"
)


class Smoke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: Literal["info", "warning", "error"]
    component: str = Field(max_length=60)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--down-check", action="store_true")
    ap.add_argument("--roles", nargs="*", default=["scout", "detective", "judge", "scribe"])
    args = ap.parse_args(argv)
    cfg = load_models_config()
    msgs = [
        {"role": "system", "content": "Classify the log line. Reply with JSON only: "
         '{"level": "info|warning|error", "component": "<short name>"}.'},
        {"role": "user", "content": EXCERPT},
    ]  # fmt: skip
    ok = True
    for role in args.roles:
        t0 = time.perf_counter()
        try:
            out = call(role, msgs, Smoke, config=cfg, sessions=None)
            secs = time.perf_counter() - t0
            tag = cfg.roles[role].ollama_tag
            print(f"{role:9s} {tag:12s} OK  {secs:6.1f} s  {out.model_dump_json()}")
        except LLMError as exc:
            ok = False
            print(f"{role:9s} {cfg.roles[role].ollama_tag:12s} FAIL {type(exc).__name__}: {exc}")
    if args.down_check:
        closed = {"api_base_default": "http://127.0.0.1:9", "api_base_env": "_UNSET_"}
        down = cfg.model_copy(update=closed)
        import litellm  # noqa: F401  (first import takes seconds; keep it out of the timing)

        t0 = time.perf_counter()
        try:
            call("scout", msgs, Smoke, config=down, sessions=None, overrides={"timeout_s": 5})
            print("down-check FAIL: a call to a closed port returned")
            ok = False
        except LLMUnavailable as exc:
            secs = time.perf_counter() - t0
            within = secs < 3 * 5 + 1.5 + 2  # 3 attempts x 5 s timeout + backoff + margin
            ok &= within
            print(f"down-check {'OK' if within else 'FAIL'}: LLMUnavailable after {secs:.1f} s "
                  f"({str(exc)[:90]})")  # fmt: skip
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
