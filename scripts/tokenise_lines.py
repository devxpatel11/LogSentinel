"""Tokenise 20 lines with real model tokenisers and count tokens (J0).

    python scripts/tokenise_lines.py [--ollama]

Groups (5 lines each): HDFS log lines, BGL log lines, lines dominated by long IDs (block ids,
paths, hex addresses, IPs), plain English sentences. Log lines are copied verbatim from
data/raw (LogHub HDFS_v1 and BGL); the English sentences were written for this test.

Tokenisers (Hugging Face ``tokenizers``; tokenizer.json downloaded once into the HF cache):
  Qwen/Qwen3-8B                  Apache-2.0, not gated   (the DETECTIVE model, qwen3:8b)
  microsoft/Phi-4-mini-instruct  MIT, not gated          (the JUDGE/SCRIBE model, phi4-mini)
Llama 3.2 and Gemma 3 repositories are gated on Hugging Face (licence acceptance), so with
``--ollama`` their counts are read from Ollama instead: ``prompt_eval_count`` of a raw prompt
(no chat template) minus the count for a one-character prompt, i.e. minus BOS-type overhead.
Counts never include special tokens. Writes reports/llm/tokenisation.json and .md.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "llm"

LINES: dict[str, list[str]] = {
    "HDFS": [
        "081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_-1608999687919862906 src: /10.250.19.102:54106 dest: /10.250.19.102:50010",
        "081109 203519 145 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_-1608999687919862906 terminating",
        "081109 203523 148 INFO dfs.DataNode$DataXceiver: 10.250.11.100:50010 Served block blk_-3544583377289625738 to /10.250.19.102",
        "081109 203633 147 INFO dfs.DataNode$DataXceiver: writeBlock blk_-3102267849859399193 received exception java.net.SocketTimeoutException",
        "081109 203552 13 INFO dfs.DataBlockScanner: Verification succeeded for blk_-9073992586687739851",
    ],
    "BGL": [
        "KERNDTLB 1117955293 2005.06.05 R20-M0-N2-C:J10-U11 2005-06-05-00.08.13.410695 R20-M0-N2-C:J10-U11 RAS KERNEL FATAL data TLB error interrupt",
        "- 1117839085 2005.06.03 R20-M1-N5-C:J17-U01 2005-06-03-15.51.25.712950 R20-M1-N5-C:J17-U01 RAS KERNEL INFO generating core.304",
        "KERNMNTF 1123108534 2005.08.03 R00-M0-NC-I:J18-U11 2005-08-03-15.35.34.555500 R00-M0-NC-I:J18-U11 RAS KERNEL FATAL Lustre mount FAILED : bglio11 : block_id : location",
        "KERNMC 1117961699 2005.06.05 R11-M0-NB-C:J07-U11 2005-06-05-01.54.59.497454 R11-M0-NB-C:J07-U11 RAS KERNEL FATAL machine check interrupt",
        "- 1117838570 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-15.42.50.363779 R02-M1-N0-C:J12-U11 RAS KERNEL INFO instruction cache parity error corrected",
    ],
    "long IDs": [
        "081109 203529 29 INFO dfs.FSNamesystem: BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000079_0/part-00079. blk_7854771516489510256",
        "081109 204524 19 INFO dfs.FSDataset: Deleting block blk_-8213344449220111733 file /mnt/hadoop/dfs/data/current/subdir39/blk_-8213344449220111733",
        "081109 203519 29 INFO dfs.FSNamesystem: BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.10.6:50010 is added to blk_-1608999687919862906 size 91178",
        "- 1117839710 2005.06.03 R16-M1-N2-C:J17-U01 2005-06-03-16.01.50.945374 R16-M1-N2-C:J17-U01 RAS KERNEL INFO CE sym 0, at 0x0b8580c0, mask 0x10",
        "APPREAD 1117869872 2005.06.04 R23-M1-N8-I:J18-U11 2005-06-04-00.24.32.398284 R23-M1-N8-I:J18-U11 RAS APP FATAL ciod: failed to read message prefix on control stream (CioStream socket to 172.16.96.116:33399",
    ],
    "English": [
        "The storage node stopped responding, so the cluster copied its data to other machines.",
        "After the configuration change, the service could no longer connect to its database.",
        "Most errors happened during the night, when the backup job was running.",
        "Please restart the worker and check whether the queue becomes empty again.",
        "The team agreed that the alert was a false alarm caused by a planned maintenance window.",
    ],
}  # fmt: skip
HF = {"qwen3": "Qwen/Qwen3-8B", "phi4-mini": "microsoft/Phi-4-mini-instruct"}
OLLAMA = ["llama3.2:3b", "gemma3:4b"]


def hf_counts() -> tuple[dict[str, list[int]], dict[str, list[list[str]]]]:
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    counts, pieces = {}, {}
    for name, repo in HF.items():
        tok = Tokenizer.from_file(hf_hub_download(repo, "tokenizer.json"))
        encs = [tok.encode(x, add_special_tokens=False) for g in LINES.values() for x in g]
        counts[name] = [len(e.ids) for e in encs]
        pieces[name] = [[tok.decode([i]) for i in e.ids] for e in encs]
    return counts, pieces


def ollama_counts(url: str) -> dict[str, list[int]]:
    import httpx

    def n(model: str, text: str) -> int:
        r = httpx.post(f"{url}/api/generate", json={
            "model": model, "prompt": text, "raw": True, "stream": False,
            "options": {"num_predict": 1, "temperature": 0}, "keep_alive": "2m"},
            timeout=600)  # fmt: skip
        r.raise_for_status()
        return int(r.json()["prompt_eval_count"])

    out = {}
    for model in OLLAMA:
        base = n(model, "a") - 1  # tokens added around any raw prompt (e.g. BOS)
        out[model] = [n(model, x) - base for g in LINES.values() for x in g]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--ollama", action="store_true", help="also count with llama3.2 and gemma3")
    ap.add_argument("--url", default="http://localhost:11434")
    args = ap.parse_args(argv)
    counts, pieces = hf_counts()
    if args.ollama:
        counts |= ollama_counts(args.url)
    flat = [(g, x) for g, xs in LINES.items() for x in xs]
    names = list(counts)
    md = ["| # | Group | Chars | " + " | ".join(names) + " |",
          "|---:|---|---:|" + "---:|" * len(names)]  # fmt: skip
    for i, (g, x) in enumerate(flat):
        md.append(f"| {i + 1} | {g} | {len(x)} | " + " | ".join(str(counts[n][i]) for n in names)
                  + " |")  # fmt: skip
    md += ["", "Characters per token (higher = cheaper), mean over the 5 lines of each group:", "",
           "| Group | " + " | ".join(names) + " |", "|---|" + "---:|" * len(names)]  # fmt: skip
    summary: dict[str, dict[str, float]] = {}
    for g in LINES:
        idx = [i for i, (gg, _) in enumerate(flat) if gg == g]
        row = {n: statistics.mean(len(flat[i][1]) / counts[n][i] for i in idx) for n in names}
        summary[g] = row
        md.append(f"| {g} | " + " | ".join(f"{row[n]:.2f}" for n in names) + " |")
    md += ["", "How Qwen3 splits three examples (one token per `|`):", ""]
    for i in (0, 12, 15):
        md.append(f"- line {i + 1}: `" + "|".join(pieces["qwen3"][i]).replace("`", "'") + "`")
    text = "\n".join(md) + "\n"
    print(text)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tokenisation.md").write_text(text, encoding="utf-8")
    data = {"lines": flat, "counts": counts, "chars_per_token": summary}
    (OUT / "tokenisation.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
