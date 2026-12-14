"""scripts/run_e2e.py bookkeeping: per-role valid counts from real orchestrator stats (mocked LLM)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_e2e  # noqa: E402

from tests.test_orchestrator import DET_BAD, DET_ONE, INVALID, REPORT_NO_CAUSE, UNSUP, run, script


def row(out) -> dict:
    return {"stats": out.stats, "state": out.state.value, "seconds": out.seconds,
            "verified_cause": bool(out.report and out.report.verified_cause),
            "runbook_ids": [c.id for c in out.chunks]}  # fmt: skip


def test_happy_path_all_roles_valid():
    out, _ = run(script())
    assert run_e2e.role_counts(row(out)) == {
        "scout": (1, 1), "detective": (1, 1), "judge": (2, 2), "scribe": (1, 1)}  # fmt: skip


def test_failures_are_counted_against_the_role():
    out, _ = run(script(scout=INVALID, detective=DET_BAD, scribe=REPORT_NO_CAUSE))
    c = run_e2e.role_counts(row(out))
    assert c["scout"] == (0, 1) and c["detective"] == (0, 1) and "judge" not in c
    out, _ = run(script(detective=DET_ONE, judge=INVALID, scribe=REPORT_NO_CAUSE))
    c = run_e2e.role_counts(row(out))
    assert c["judge"] == (0, 3) and c["detective"] == (3, 3)  # 3 rounds, each claim a fallback
    out, _ = run(script(scribe="Exactly 4242 requests failed."))
    assert run_e2e.role_counts(row(out))["scribe"] == (0, 1)


def test_summary_flags_roles_below_kill_line():
    good, _ = run(script())
    bad, _ = run(script(detective=DET_ONE, judge=UNSUP, scribe=REPORT_NO_CAUSE))
    s = run_e2e.summarise([row(good), row(bad)])
    assert s["per_role_valid"]["judge"]["n"] == 5 and s["below_kill_line"] == []
    s = run_e2e.summarise([row(good), row(run(script(scout=INVALID))[0])])
    assert s["below_kill_line"] == ["scout"]


def test_scribe_off_is_not_counted_as_a_role():
    out, _ = run(script(), use_scribe=False)
    assert run_e2e.role_counts(row(out)) == {
        "scout": (1, 1), "detective": (1, 1), "judge": (2, 2)}  # fmt: skip


def test_existing_result_is_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(run_e2e, "OUT", tmp_path)
    (tmp_path / "run30_x.json").write_text("{}", encoding="utf-8")
    assert run_e2e.main(["--n", "30", "--tag", "x"]) == 2
    assert (tmp_path / "run30_x.json").read_text(encoding="utf-8") == "{}"


def test_no_save_writes_nothing(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from tests.test_orchestrator import BUNDLE

    out, _ = run(script(), use_scribe=False)

    class FakeOrchestrator:
        def __init__(self, deps, limits):
            assert deps.use_scribe is False  # the runtime default
            self.recorder = None

        def run(self, bundle, max_score):
            return out

    monkeypatch.setattr(run_e2e, "OUT", tmp_path)
    monkeypatch.setattr(run_e2e, "load", lambda split: [({"source": "x", "label": "y"}, BUNDLE)])
    monkeypatch.setattr(run_e2e, "Orchestrator", FakeOrchestrator)
    monkeypatch.setattr(
        run_e2e.RunbookRetriever,
        "from_index",
        classmethod(lambda cls: SimpleNamespace(retrieve=lambda q: [])),
    )
    (tmp_path / "run3.json").write_text("{}", encoding="utf-8")
    assert run_e2e.main(["--n", "3", "--no-save"]) == 0
    assert [p.name for p in tmp_path.iterdir()] == ["run3.json"]
    printed = capsys.readouterr().out
    assert "SCRIBE off" in printed and "| scribe | not called |" in printed
