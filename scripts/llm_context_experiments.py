"""J4: context-window (needle) and sampling experiments on a local model.

    python scripts/llm_context_experiments.py [--model llama3.2:3b] [--runs 10]
        [--lengths 50 200] [--skip needle truncation temperature]

1. Needle: haystacks of real HDFS lines (a different slice per run) with one invented error
   line inserted at the start, middle or end; the model is asked for the error code. Success =
   the exact code appears in the answer. 10 runs per (length, position), temperature 0.
2. Truncation: the 200-line prompt is sent with num_ctx 2048, needle at the start and at the
   end. Ollama reports prompt_eval_count; if it is far below the tokenizer's count of the
   prompt, the input was cut, silently (the HTTP call still succeeds).
3. Temperature: one classification prompt, 10 runs each at temperature 0, 0.2 and 0.8, no
   seed; counts how many distinct answers appear and how often an answer differs from the
   most common one.

Writes reports/llm/context_experiments.json and prints the tables for docs/LLM_NOTES.md.
Raw log lines are read from data/raw (never committed); only counts and answers are saved.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

HDFS = ROOT / "data" / "raw" / "HDFS_v1" / "HDFS.log"
OUT = ROOT / "reports" / "llm" / "context_experiments.json"
URL = "http://127.0.0.1:11434/api/chat"
QUESTION = (
    "Exactly one line in the log excerpt above contains an error code of the form "
    "ZX-<digits>-<letters>. Reply with that error code only."
)


def chat(
    model: str,
    prompt: str,
    *,
    num_ctx: int,
    temperature: float,
    seed: int | None = 0,
    num_predict: int = 24,
) -> dict:
    options = {"temperature": temperature, "num_ctx": num_ctx, "num_predict": num_predict}
    if seed is not None:
        options["seed"] = seed
    body = {
        "model": model,
        "stream": False,
        "keep_alive": "10m",
        "options": options,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=900) as r:
        out = json.load(r)
    return {
        "text": out["message"]["content"].strip(),
        "prompt_tokens": out.get("prompt_eval_count"),
        "seconds": round(time.perf_counter() - t, 2),
    }


def read_lines(n: int, start: int) -> list[str]:
    lines = []
    with HDFS.open(encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if i >= start:
                lines.append(line.rstrip("\n"))
                if len(lines) == n:
                    break
    return lines


def needle_code(rng: random.Random) -> str:
    letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
    return f"ZX-{rng.randint(1000, 9999)}-{letters}"


def haystack(lines: list[str], code: str, position: str) -> str:
    needle = (
        f"081109 204655 556 ERROR dfs.DataNode$Monitor: disk controller fault {code} on /mnt/hadoop"
    )
    k = {"start": 0, "middle": len(lines) // 2, "end": len(lines)}[position]
    body = lines[:k] + [needle] + lines[k:]
    return "LOG EXCERPT:\n" + "\n".join(body) + "\n\n" + QUESTION


def count_tokens(text: str) -> int:
    from app.llm.tokens import token_counter

    return token_counter()(text)


def run_needle(model: str, lengths: list[int], runs: int) -> list[dict]:
    rng = random.Random(0)
    rows = []
    pool = read_lines(max(lengths) * runs, start=1_000_000)  # 1M lines in: past the startup noise
    for n in lengths:
        num_ctx = 16384 if n > 100 else 8192
        for position in ("start", "middle", "end"):
            hits, secs, toks = 0, [], []
            for r in range(runs):
                code = needle_code(rng)
                prompt = haystack(pool[r * n : (r + 1) * n], code, position)
                out = chat(model, prompt, num_ctx=num_ctx, temperature=0)
                hits += code in out["text"]
                secs.append(out["seconds"])
                toks.append(out["prompt_tokens"])
            row = {
                "lines": n,
                "position": position,
                "runs": runs,
                "found": hits,
                "median_prompt_tokens": sorted(toks)[len(toks) // 2],
                "num_ctx": num_ctx,
                "median_seconds": sorted(secs)[len(secs) // 2],
            }
            print(json.dumps(row), flush=True)
            rows.append(row)
    return rows


def run_truncation(model: str) -> list[dict]:
    rng = random.Random(1)
    lines = read_lines(200, start=2_000_000)
    rows = []
    for position in ("start", "end"):
        code = needle_code(rng)
        prompt = haystack(lines, code, position)
        out = chat(model, prompt, num_ctx=2048, temperature=0)
        row = {
            "num_ctx": 2048,
            "position": position,
            "prompt_tokens_by_tokenizer": count_tokens(prompt),
            "prompt_tokens_reported_by_ollama": out["prompt_tokens"],
            "found": code in out["text"],
            "answer": out["text"][:80],
        }
        print(json.dumps(row), flush=True)
        rows.append(row)
    return rows


CLASSIFY = """Classify this log excerpt into exactly one category from this list:
network, storage, resource_exhaustion, configuration, application_error, hardware, security, unknown.
Reply with the category word only.

LOG EXCERPT:
081110 103512 2215 WARN dfs.DataNode$DataXceiver: 10.250.11.53:50010:Got exception while serving blk_-5009020203888190378 to /10.250.7.230:
081110 103512 2215 INFO dfs.DataNode$DataXceiver: writeBlock blk_-5009020203888190378 received exception java.io.IOException: Connection reset by peer
081110 103513 2219 WARN dfs.DataNode$PacketResponder: IOException in BlockReceiver.run(): java.io.IOException: Broken pipe
081110 103514 2219 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_-5009020203888190378 terminating"""


def run_temperature(model: str, runs: int) -> list[dict]:
    rows = []
    for t in (0.0, 0.2, 0.8):
        answers = [
            chat(model, CLASSIFY, num_ctx=2048, temperature=t, seed=None, num_predict=8)["text"]
            .strip()
            .strip(".")
            .lower()
            for _ in range(runs)
        ]
        counts = Counter(answers)
        mode, n_mode = counts.most_common(1)[0]
        row = {
            "temperature": t,
            "runs": runs,
            "distinct_answers": len(counts),
            "answers": dict(counts),
            "differs_from_most_common": runs - n_mode,
            "most_common": mode,
        }
        print(json.dumps(row), flush=True)
        rows.append(row)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default="llama3.2:3b")
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--lengths", type=int, nargs="+", default=[50, 200])
    ap.add_argument("--skip", nargs="*", default=[])
    a = ap.parse_args()
    result = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    result["model"] = a.model
    if "needle" not in a.skip:
        result["needle"] = run_needle(a.model, a.lengths, a.runs)
    if "truncation" not in a.skip:
        result["truncation"] = run_truncation(a.model)
    if "temperature" not in a.skip:
        result["temperature"] = run_temperature(a.model, a.runs)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
