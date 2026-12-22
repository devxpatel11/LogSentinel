"""Week 15 (P3) one-command reproduction: checksum gate, content comparison, two-run comparison."""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))

import reproduce  # noqa: E402


def write_listing(tmp_path: Path, files: dict[str, bytes]) -> Path:
    lines = []
    for name, data in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
        lines.append(f"{hashlib.sha256(data).hexdigest()} *{name}")
    listing = tmp_path / "data.sha256"
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return listing


def test_checksums_pass_on_unchanged_copies(tmp_path):
    listing = write_listing(tmp_path, {"raw/a.log": b"line 1\n", "raw/b.csv": b"x,y\n"})
    rows = reproduce.check_sums(listing, tmp_path)
    assert [r["ok"] for r in rows] == [True, True]


def test_altered_copy_stops_the_run_before_anything_is_rebuilt(tmp_path, monkeypatch):
    listing = write_listing(tmp_path, {"raw/a.log": b"line 1\n"})
    (tmp_path / "raw" / "a.log").write_bytes(b"line 1 tampered\n")
    called = []
    monkeypatch.setattr(reproduce, "run", lambda *a, **k: called.append(a) or (0, "", 0.0))
    code = reproduce.main(["--sums", str(listing), "--data-root", str(tmp_path)])
    assert code == 2 and called == []  # exit 2, no rebuild or training step started


def test_missing_input_is_a_failure(tmp_path):
    listing = write_listing(tmp_path, {"raw/a.log": b"x"})
    (tmp_path / "raw" / "a.log").unlink()
    (row,) = reproduce.check_sums(listing, tmp_path)
    assert not row["ok"] and row["missing"]


def test_npz_content_digest_ignores_zip_write_time(tmp_path):
    a = np.arange(10, dtype=np.int32)
    np.savez_compressed(tmp_path / "one.npz", x=a, y=a * 2)
    time.sleep(2.1)  # zip entries store a 2-second-resolution timestamp
    np.savez_compressed(tmp_path / "two.npz", x=a, y=a * 2)
    np.savez_compressed(tmp_path / "three.npz", x=a, y=a * 3)
    d = reproduce.content_digest
    assert d(tmp_path / "one.npz") == d(tmp_path / "two.npz")
    assert d(tmp_path / "one.npz") != d(tmp_path / "three.npz")


def test_json_digest_ignores_formatting_only(tmp_path):
    (tmp_path / "a.json").write_text('{"b": 1, "a": [1, 2]}', encoding="utf-8")
    (tmp_path / "b.json").write_text('{\n "a": [1, 2],\n "b": 1\n}', encoding="utf-8")
    (tmp_path / "c.json").write_text('{"a": [2, 1], "b": 1}', encoding="utf-8")
    d = reproduce.content_digest
    assert d(tmp_path / "a.json") == d(tmp_path / "b.json") != d(tmp_path / "c.json")


def test_json_digest_ignores_the_build_time_only(tmp_path):
    """Week 15 P3 run 1: features/meta.json differed only in "built"; every array was identical."""
    (tmp_path / "a.json").write_text('{"built": "2026-12-06T12:02:36", "n": 44}', encoding="utf-8")
    (tmp_path / "b.json").write_text('{"built": "2026-12-22T06:02:44", "n": 44}', encoding="utf-8")
    (tmp_path / "c.json").write_text('{"built": "2026-12-22T06:02:44", "n": 45}', encoding="utf-8")
    d = reproduce.content_digest
    assert d(tmp_path / "a.json") == d(tmp_path / "b.json") != d(tmp_path / "c.json")


def test_compare_trees_flags_a_changed_file(tmp_path):
    for sub, val in (("canon", 1), ("rebuilt", 1)):
        (tmp_path / sub).mkdir()
        np.save(tmp_path / sub / "same.npy", np.array([val]))
        np.save(tmp_path / sub / "diff.npy", np.array([val if sub == "canon" else 9]))
    rows = reproduce.compare_trees(tmp_path / "canon", tmp_path / "rebuilt",
                                   ["same.npy", "diff.npy", "absent.npy"])  # fmt: skip
    assert [r["identical"] for r in rows] == [True, False, False]


def test_two_runs_compared_within_tolerance():
    prev = {"started": "t0", "reproduced_f1": {"mlp_seed0": 0.9952, "lstm_seed0": 0.7320}}
    cur = {"reproduced_f1": {"mlp_seed0": 0.9952, "lstm_seed0": 0.7390}}
    c = reproduce.compare_runs(prev, cur)
    assert c["within_tolerance"] and c["max_abs_diff"] == 0.007
    cur["reproduced_f1"]["lstm_seed0"] = 0.7500
    assert not reproduce.compare_runs(prev, cur)["within_tolerance"]
    assert not reproduce.compare_runs({}, cur)["within_tolerance"]  # nothing to compare


def test_logged_commands_carry_no_absolute_paths():
    """Week 15 P3: the first reports carried the rebuild folder's absolute path (a user name)."""
    log: list[str] = []
    code, _, _ = reproduce.run(["-c", "pass", str(reproduce.ROOT / "data" / "reproduce")], log)
    assert code == 0 and str(reproduce.ROOT) not in log[0] and "data" in log[0]
