"""Benchmark the four LLM roles: latency, speed, RAM, schema-valid rate (J3).

    python scripts/llm_bench.py --out docs/LLM_BENCH.md [--prompts 30] [--roles scout judge]

Protocol (TESTER "LLM benchmark protocol", docs/agents/reviews/week09_j3_tester_bench.md):
* Stop Docker and other heavy apps first; the script records free RAM and page-file use before
  and after each role so swapping is visible (page file growing = the model did not fit), and
  whether Docker Desktop is running at each of these checks (it started itself during run 4; the
  report header names any disturbed role or pipeline run).
* Per role (model and options from configs/models.yaml): ALL models unloaded -> COLD call (load
  time measured; the model's own ``ollama ps`` line is kept, with a 2-minute keep_alive so even
  a keep_alive-0 role is still visible), 1 warm-up call on a line that is not one of the 30
  prompts (excluded), then the 30 fixed prompts at temperature 0. All models are unloaded again
  and re-warmed before the second pass at the role's temperature, seed 0. One call per prompt and
  temperature (60 measured calls).
* Why unload between passes: Ollama keeps a prompt cache while a model stays loaded. Run 1
  (reports/llm/bench_run1_cache_contaminated.json) sent the same 30 prompts twice in a row and
  the second pass got its prompts from the cache (time to first token 2.5 s -> 0.1 s for SCOUT),
  which measures nothing a new incident would see. Each role is also measured alone, so another
  role's model cannot squeeze its RAM (run 1: free RAM 0.76 GB and +2.3 GB page file in JUDGE).
* Each prompt asks for a tiny role-shaped JSON object about a real 5-line excerpt from the
  LogHub 2k samples (data/samples). Ollama gets the JSON schema in ``format``; the reply is then
  validated with Pydantic; invalid -> up to 2 retries with the error appended.
* Recorded per call from Ollama's own counters: total, load, prompt-eval and eval durations,
  prompt and output tokens. Time to first token ~ load + prompt eval (non-streaming).
* A call that hits the role's timeout (configs/models.yaml timeout_s) counts as NOT schema-valid
  and is not retried; its wall time stays in the latency columns and it is excluded from the
  speed columns. All models are then unloaded, because Ollama keeps working on a request after
  the client gave up (run 2: one SCRIBE request stalled 1 h 2 min server-side and blocked every
  later request). Results are saved after each role; ``--resume`` continues a broken run.
* Pipeline: scout -> detective -> judge -> scribe on 3 excerpts with the configured keep_alive,
  total time including reloads; free RAM and the loaded models are recorded before each step.
  ``--pipeline-only LABEL [--keep-alive judge=0 ...]`` runs only this part (keep_alive
  experiments) and writes reports/llm/pipeline_LABEL.json.
Rejection rules: schema-valid after <= 2 retries below 90% for a role, or p95 above --p95-limit.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, ValidationError  # noqa: E402

from app.llm.config import load_models_config  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
OUT_JSON = ROOT / "reports" / "llm" / "bench.json"


class Scout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal[
        "resource_exhaustion", "network", "storage", "application_error",
        "configuration", "dependency_failure", "security_suspected", "unknown",
    ]  # fmt: skip
    needs_analysis: bool


class Detective(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hypothesis: str = Field(min_length=10, max_length=300)
    confidence: float = Field(ge=0, le=1)


class Judge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["supported", "contradicted", "insufficient_evidence"]
    reason: str = Field(min_length=5, max_length=300)


class Scribe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=5, max_length=100)
    summary: str = Field(min_length=20, max_length=600)


SCHEMAS = {"scout": Scout, "detective": Detective, "judge": Judge, "scribe": Scribe}
TASKS = {
    "scout": "Classify the dominant problem in these log lines. JSON only: "
             '{"category": one of resource_exhaustion|network|storage|application_error|'
             'configuration|dependency_failure|security_suspected|unknown, "needs_analysis": bool}',
    "detective": "Propose the single most likely cause of these log lines. JSON only: "
                 '{"hypothesis": "<one sentence>", "confidence": <0..1>}',
    "judge": "Hypothesis: 'a network problem between nodes'. Is it supported by these log lines? "
             'JSON only: {"verdict": "supported|contradicted|insufficient_evidence", '
             '"reason": "<one sentence>"}',
    "scribe": "Write a short incident note for these log lines. JSON only: "
              '{"title": "<max 10 words>", "summary": "<2 sentences>"}',
}  # fmt: skip


def excerpts(n: int) -> list[str]:
    """n fixed 5-line excerpts, alternating HDFS and BGL, spread over the 2k samples."""
    hdfs = (SAMPLES / "HDFS_2k.log").read_text(encoding="utf-8").splitlines()
    bgl = [ln.split(" ", 1)[1] for ln in (SAMPLES / "BGL_2k.log").read_text(
        encoding="utf-8").splitlines()]  # tag column removed (it is the label)  # fmt: skip
    out = []
    for i in range(n):
        src = hdfs if i % 2 == 0 else bgl
        start = (i // 2) * (len(src) - 5) // max(1, n // 2)
        out.append("\n".join(src[start : start + 5]))
    return out


def mem() -> dict[str, float]:
    # Docker Desktop is checked too: it can start itself while a run is going (it did in run 4,
    # docs/LLM_BENCH.md) and its VM takes RAM and CPU from the models.
    ps = ("$o=Get-CimInstance Win32_OperatingSystem; $p=(Get-CimInstance Win32_PageFileUsage | "
          "Measure-Object CurrentUsage -Sum).Sum; $d=@(Get-Process 'Docker Desktop',"
          "'com.docker.backend' -ErrorAction SilentlyContinue).Count; "
          "\"$($o.FreePhysicalMemory) $p $d\"")  # fmt: skip
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                             text=True, timeout=30).stdout.split()  # fmt: skip
        return {"free_gb": round(int(out[0]) / 1024 / 1024, 2), "pagefile_mb": float(out[1]),
                "docker": int(out[2]) > 0}  # fmt: skip
    except Exception:
        return {}


def ollama_ps() -> str:
    return subprocess.run(["ollama", "ps"], capture_output=True, text=True).stdout.strip()


WARMUP = "081109 203615 148 INFO dfs.DataNode$PacketResponder: warm-up line, not a benchmark prompt"


def stop_all() -> None:
    """Unload every loaded model: RAM, KV cache and prompt cache start clean."""
    for line in ollama_ps().splitlines()[1:]:
        if line.strip():
            subprocess.run(["ollama", "stop", line.split()[0]], capture_output=True)


def ps_line(tag: str) -> str:
    """The header and this model's row of ``ollama ps`` (``phi4-mini`` = ``phi4-mini:latest``)."""
    rows = ollama_ps().splitlines()
    name = tag if ":" in tag else tag + ":latest"
    return "\n".join(rows[:1] + [r for r in rows[1:] if r.split() and r.split()[0] == name])


def chat(url: str, role_cfg, messages: list[dict], schema: type[BaseModel], temp: float) -> dict:  # type: ignore[no-untyped-def]
    body = {
        "model": role_cfg.ollama_tag, "messages": messages, "stream": False,
        "format": schema.model_json_schema(), "keep_alive": role_cfg.keep_alive,
        "options": {"temperature": temp, "top_p": role_cfg.top_p, "num_ctx": role_cfg.num_ctx,
                    "num_predict": role_cfg.max_tokens, "seed": role_cfg.seed or 0},
    }  # fmt: skip
    if role_cfg.think is not None:
        body["think"] = role_cfg.think
    t0 = time.perf_counter()
    r = httpx.post(f"{url}/api/chat", json=body, timeout=role_cfg.timeout_s)
    r.raise_for_status()
    j = r.json()
    ns = 1e9
    return {
        "wall_s": time.perf_counter() - t0,
        "total_s": j.get("total_duration", 0) / ns, "load_s": j.get("load_duration", 0) / ns,
        "prompt_s": j.get("prompt_eval_duration", 0) / ns, "eval_s": j.get("eval_duration", 0) / ns,
        "prompt_tokens": j.get("prompt_eval_count", 0), "output_tokens": j.get("eval_count", 0),
        "content": j["message"]["content"],
    }  # fmt: skip


def run_prompt(url, cfg, role, excerpt, temp) -> dict:  # type: ignore[no-untyped-def]
    schema = SCHEMAS[role]
    messages = [{"role": "system", "content": TASKS[role]}, {"role": "user", "content": excerpt}]
    calls = []
    for attempt in range(3):
        t0 = time.perf_counter()
        try:
            c = chat(url, cfg, messages, schema, temp)
        except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            stop_all()  # Ollama does not cancel the request when the client gives up
            c = {"wall_s": time.perf_counter() - t0, "total_s": 0.0, "load_s": 0.0,
                 "prompt_s": 0.0, "eval_s": 0.0, "prompt_tokens": 0, "output_tokens": 0,
                 "content": "", "error": type(exc).__name__}  # fmt: skip
            calls.append(c)
            return {"valid": False, "first_valid": False, "attempts": attempt + 1,
                    "call": calls[0], "all_s": sum(x["wall_s"] for x in calls),
                    "error": c["error"]}  # fmt: skip
        calls.append(c)
        try:
            schema.model_validate_json(c["content"])
            return {"valid": True, "first_valid": attempt == 0, "attempts": attempt + 1,
                    "call": calls[0], "all_s": sum(x["wall_s"] for x in calls)}  # fmt: skip
        except ValidationError as exc:
            messages = messages + [
                {"role": "assistant", "content": c["content"][:1000]},
                {"role": "user", "content": f"Invalid: {str(exc)[:200]}. Return only the JSON."},
            ]
    return {"valid": False, "first_valid": False, "attempts": 3, "call": calls[0],
            "all_s": sum(x["wall_s"] for x in calls)}  # fmt: skip


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion k/n (stays inside [0, 1], fine at k = n).

    With 30 prompts, 30/30 valid only shows the true rate is above ~0.89 (TESTER J3 review).
    """
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def pct(xs: list[float], p: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, round(p * (len(s) - 1)))]


def bench_role(url, cfg, role, prompts, log) -> dict:  # type: ignore[no-untyped-def]
    rc = cfg.roles[role]
    stop_all()
    before = mem()
    probe = rc.model_copy(update={"keep_alive": "2m"})  # stay loaded long enough to read its size
    cold = chat(url, probe, [{"role": "user", "content": prompts[0]}], SCHEMAS[role], 0.0)
    loaded = ps_line(rc.ollama_tag)
    stop_all()
    res: dict = {"model": rc.ollama_tag, "cold": {k: v for k, v in cold.items() if k != "content"},
                 "ollama_ps": loaded, "mem_before": before}  # fmt: skip
    for label, temp in (("t0", 0.0), ("role_t", rc.temperature)):
        stop_all()  # empty prompt cache for every pass
        chat(url, rc, [{"role": "user", "content": WARMUP}], SCHEMAS[role], 0.0)  # warm-up
        rows = []
        for i, ex in enumerate(prompts):
            rows.append(run_prompt(url, rc, role, ex, temp))
            state = "ok" if rows[-1]["valid"] else rows[-1].get("error", "INVALID")
            log(f"  {role} {label} {i + 1}/{len(prompts)} {rows[-1]['call']['wall_s']:.1f} s "
                f"{state}")  # fmt: skip
        first = [r["call"] for r in rows]
        ok = [c for c in first if "error" not in c] or [{"load_s": 0.0, "prompt_s": 0.0,
                                                         "output_tokens": 0, "prompt_tokens": 0,
                                                         "eval_s": 0.0}]  # fmt: skip
        res[label] = {
            "temperature": temp,
            "n": len(rows),
            "schema_valid_first": sum(r["first_valid"] for r in rows) / len(rows),
            "schema_valid_after_retries": sum(r["valid"] for r in rows) / len(rows),
            "schema_valid_ci95": wilson(sum(r["valid"] for r in rows), len(rows)),
            "latency_median_s": statistics.median(c["wall_s"] for c in first),
            "latency_p95_s": pct([c["wall_s"] for c in first], 0.95),
            "with_retries_p95_s": pct([r["all_s"] for r in rows], 0.95),
            "tokens_per_s": statistics.median([c["output_tokens"] / c["eval_s"]
                                               for c in ok if c["eval_s"] > 0] or [0.0]),
            "prompt_tokens_per_s": statistics.median([c["prompt_tokens"] / c["prompt_s"]
                                                      for c in ok if c["prompt_s"] > 0] or [0.0]),
            "ttft_median_s": statistics.median(c["load_s"] + c["prompt_s"] for c in ok),
            "output_tokens_median": statistics.median(c["output_tokens"] for c in ok),
            "prompt_tokens_median": statistics.median(c["prompt_tokens"] for c in ok),
            "errors": [{"prompt": i + 1, "error": r["error"], "wall_s": round(r["all_s"], 1)}
                       for i, r in enumerate(rows) if "error" in r],
        }  # fmt: skip
    res["mem_after"] = mem()
    return res


def pipeline(url, cfg, prompts, log) -> list[dict]:  # type: ignore[no-untyped-def]
    stop_all()  # starts from nothing loaded, like the first incident after a quiet period
    out = []
    for ex in prompts[:3]:
        steps = {}
        t0 = time.perf_counter()
        for role in ("scout", "detective", "judge", "scribe"):
            rc = cfg.roles[role]
            loaded = [r.split()[0] for r in ollama_ps().splitlines()[1:] if r.strip()]
            m = mem()  # measured before the call, outside its timing
            c = run_prompt(url, rc, role, ex, rc.temperature)
            steps[role] = {"wall_s": round(c["all_s"], 2), "load_s": round(c["call"]["load_s"], 2),
                           "free_gb_before": m.get("free_gb"), "loaded_before": loaded,
                           "docker_before": m.get("docker")}  # fmt: skip
        out.append({"total_s": round(time.perf_counter() - t0, 1), "steps": steps})
        log(f"  pipeline {len(out)}/3 {out[-1]['total_s']} s")
    return out


def docker_note(res: dict) -> str:
    """Say whether Docker Desktop was seen running at any memory check of the run."""
    flags = [(role, r[k].get("docker")) for role, r in res["roles"].items()
             for k in ("mem_before", "mem_after")]  # fmt: skip
    runs = enumerate(res.get("pipeline", []), 1)
    flags += [(f"pipeline {i}", s.get("docker_before")) for i, p in runs
              for s in p["steps"].values()]  # fmt: skip
    hit = sorted({name for name, f in flags if f})
    unknown = sorted({name for name, f in flags if f is None})
    if hit:
        return (
            f"**Docker Desktop was running during: {', '.join(hit)} (those numbers are disturbed)**"
        )
    if unknown and len(unknown) < len({name for name, _ in flags}):
        return (f"Docker stopped (checked during the run except for {', '.join(unknown)}, "
                "which only had the start check)")  # fmt: skip
    if unknown:
        return "Docker stopped at the start (not re-checked during the run)"
    return "Docker stopped (checked before and after every role and before every pipeline step)"


def markdown(res: dict, limit: float) -> str:
    L = [f"Measured {res['date']} on the laptop in docs/HARDWARE.md (CPU only), "
         f"{docker_note(res)}. "
         f"{res['prompts']} fixed prompts per role, one call per prompt and temperature, after one "
         "excluded warm-up. Command: `python scripts/llm_bench.py --out docs/LLM_BENCH.md`; raw "
         "numbers: `reports/llm/bench.json`.", "",
         "| Role | Model | Temp | Median s | p95 s | p95 with retries s | Output tok/s | "
         "Prompt tok/s | TTFT median s | Schema-valid 1st try | Schema-valid after <= 2 retries "
         "[95% CI] |",
         "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]  # fmt: skip
    for role, r in res["roles"].items():
        for label in ("t0", "role_t"):
            m = r[label]
            lo, hi = m["schema_valid_ci95"]
            L.append(f"| {role} | {r['model']} | {m['temperature']} | "
                     f"{m['latency_median_s']:.1f} | {m['latency_p95_s']:.1f} | "
                     f"{m['with_retries_p95_s']:.1f} | "
                     f"{m['tokens_per_s']:.1f} | {m['prompt_tokens_per_s']:.0f} | "
                     f"{m['ttft_median_s']:.1f} | {m['schema_valid_first']:.0%} | "
                     f"**{m['schema_valid_after_retries']:.0%}** "
                     f"[{lo:.0%}, {hi:.0%}] |")  # fmt: skip
    errs = [f"{role} {label} prompt {e['prompt']}: {e['error']} after {e['wall_s']} s"
            for role, r in res["roles"].items() for label in ("t0", "role_t")
            for e in r[label].get("errors", [])]  # fmt: skip
    L += ["", "Calls that failed at the transport level (counted as not schema-valid): "
          + ("; ".join(errs) if errs else "none") + "."]  # fmt: skip
    L += ["", "| Role | Cold call s (load s) | Size in RAM (`ollama ps`) | "
          "Free RAM before / after GB | Page file before / after MB |",
          "|---|---|---|---|---|"]  # fmt: skip
    for role, r in res["roles"].items():
        size = " ".join(r["ollama_ps"].splitlines()[1].split()[2:4]) if r["ollama_ps"].count(
            "\n") else "?"  # fmt: skip
        b, a = r["mem_before"], r["mem_after"]
        L.append(f"| {role} | {r['cold']['wall_s']:.1f} ({r['cold']['load_s']:.1f}) | {size} | "
                 f"{b.get('free_gb', '?')} / {a.get('free_gb', '?')} | "
                 f"{b.get('pagefile_mb', '?')} / {a.get('pagefile_mb', '?')} |")  # fmt: skip
    L += ["", "Pipeline (scout -> detective -> judge -> scribe, configured keep_alive, role "
          "temperatures), 3 excerpts:", ""]  # fmt: skip
    for i, p in enumerate(res["pipeline"], 1):
        steps = ", ".join(
            f"{k} {v['wall_s']} s (load {v['load_s']} s)" for k, v in p["steps"].items()
        )
        L.append(f"- run {i}: **{p['total_s']} s** total: {steps}")
    bad = [
        f"{role} ({label})"
        for role, r in res["roles"].items()
        for label in ("t0", "role_t")
        if r[label]["schema_valid_after_retries"] < 0.9 or r[label]["latency_p95_s"] > limit
    ]
    L += ["", f"Rejection rules: schema-valid after <= 2 retries < 90%, or p95 > {limit:.0f} s. "
          + (f"**Rejected: {', '.join(bad)}.**" if bad else "No role rejected.")]  # fmt: skip
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "LLM_BENCH.md")
    ap.add_argument("--prompts", type=int, default=30)
    ap.add_argument("--roles", nargs="+", default=["scout", "detective", "judge", "scribe"])
    ap.add_argument("--p95-limit", type=float, default=120.0)
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--resume", action="store_true", help="reuse roles saved by a broken run")
    ap.add_argument(
        "--pipeline-only",
        metavar="LABEL",
        help="run only the pipeline; write reports/llm/pipeline_LABEL.json",
    )
    ap.add_argument("--keep-alive", nargs="+", default=[], metavar="ROLE=VALUE",
                    help="override keep_alive per role, e.g. judge=0 scribe=0")  # fmt: skip
    args = ap.parse_args(argv)
    cfg = load_models_config()
    for item in args.keep_alive:
        role, value = item.split("=", 1)
        ka: str | int = int(value) if value.isdigit() else value
        cfg.roles[role] = cfg.roles[role].model_copy(update={"keep_alive": ka})
    prompts = excerpts(args.prompts)

    def log(msg: str) -> None:
        print(msg, flush=True)

    if args.pipeline_only:
        runs = pipeline(args.url, cfg, prompts, log)
        out = OUT_JSON.parent / f"pipeline_{args.pipeline_only}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "keep_alive": {r: cfg.roles[r].keep_alive for r in cfg.roles},
            "runs": runs}, indent=2), encoding="utf-8")  # fmt: skip
        log(f"wrote {out.relative_to(ROOT).as_posix()}")
        return 0

    res = {"date": datetime.now(UTC).strftime("%Y-%m-%d"), "prompts": len(prompts), "roles": {}}
    partial = OUT_JSON.with_suffix(".partial.json")
    if args.resume and partial.exists():
        res = json.loads(partial.read_text(encoding="utf-8"))
        log(f"resuming; saved roles: {', '.join(res['roles'])}")
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    for role in args.roles:
        if role in res["roles"]:
            continue
        log(f"== {role} ({cfg.roles[role].ollama_tag})")
        res["roles"][role] = bench_role(args.url, cfg, role, prompts, log)
        partial.write_text(json.dumps(res, indent=2), encoding="utf-8")
    res["pipeline"] = pipeline(args.url, cfg, prompts, log)
    partial.unlink(missing_ok=True)
    OUT_JSON.write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = markdown(res, args.p95_limit)
    marker_b, marker_e = "<!-- BENCH:BEGIN -->", "<!-- BENCH:END -->"
    if args.out.exists() and marker_b in args.out.read_text(encoding="utf-8"):
        text = args.out.read_text(encoding="utf-8")
        head, rest = text.split(marker_b, 1)
        args.out.write_text(head + marker_b + "\n" + md + marker_e + rest.split(marker_e, 1)[1],
                            encoding="utf-8")  # fmt: skip
    else:
        args.out.write_text(
            f"# LLM benchmark (J3)\n\n{marker_b}\n{md}{marker_e}\n", encoding="utf-8"
        )
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
