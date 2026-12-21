"""Window detector for application logs (N0/N2), on synthetic shop logs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.incidents.bundle import build_bundle
from app.llm.tokens import estimate_tokens
from app.ml.window_detector import (
    WindowModel,
    detect_incidents,
    fit,
    parse_lines,
    template_of,
)

T0 = datetime(2027, 3, 8, 10, 0, 0, tzinfo=UTC)


def line(t: datetime, level: str, comp: str, msg: str) -> str:
    return f"{t:%Y-%m-%d %H:%M:%S}.{t.microsecond // 1000:03d} {level} {comp}: {msg}"


def healthy(start: datetime, seconds: int, rate: int = 4) -> list[str]:
    out = []
    for s in range(seconds):
        for k in range(rate):
            t = start + timedelta(seconds=s, milliseconds=250 * k)
            out.append(
                line(t, "INFO", "shop.http", f"GET /items status=200 {10 + (s + k) % 30} ms")
            )
    return out


def test_parse_and_mask():
    raw = [
        line(
            T0,
            "ERROR",
            "shop.db",
            "query items failed: OperationalError: connection to server "
            'at "dbproxy" (172.18.0.5), port 5432 failed: Connection refused',
        ),  # fmt: skip
        "Traceback (most recent call last):",
        line(T0, "INFO", "shop.http", "GET /items status=200 12 ms"),
    ]
    got = list(parse_lines(raw))
    assert len(got) == 2 and "Traceback" in got[0].raw and "Traceback" not in got[0].message
    assert got[0].template == (
        'ERROR shop.db: query items failed: OperationalError: connection to server at "dbproxy" '
        "(<IP>), port <NUM> failed: Connection refused"
    )
    assert template_of("INFO", "shop.http", "GET /items status=200 15 ms") == got[1].template


def test_fit_learns_limits_from_healthy_only():
    m = fit(parse_lines(healthy(T0, 300)))
    assert m.max_bad == 0 and m.median_volume == 120 and m.n_windows == 8
    assert WindowModel.from_json(m.to_json()) == m


def test_healthy_traffic_is_not_flagged():
    m = fit(parse_lines(healthy(T0, 300)))
    incs, verdicts = detect_incidents(m, parse_lines(healthy(T0 + timedelta(hours=1), 300)), "h")
    assert incs == [] and not any(v.flagged for v in verdicts)


def test_fault_window_is_flagged_and_bundled():
    m = fit(parse_lines(healthy(T0, 300)))
    t1 = T0 + timedelta(hours=1)
    logs = healthy(t1, 120)
    for s in range(60, 120):  # one minute of refused connections
        logs.append(line(t1 + timedelta(seconds=s, milliseconds=100), "ERROR", "shop.db",
                         "query items failed: OperationalError: connection refused"))  # fmt: skip
    logs.sort()
    incs, verdicts = detect_incidents(m, parse_lines(logs), "run1")
    flagged = [v for v in verdicts if v.flagged]
    assert len(flagged) == 2 and all(
        "novel" in v.reasons and "errors" in v.reasons for v in flagged
    )
    assert all(v.score >= 0.9 for v in flagged)
    assert len(incs) == 1
    b = build_bundle(incs[0], m.rarity(), estimate_tokens)
    assert any("connection refused" in ln.text for ln in b.lines)
    assert b.n_sessions == 2


def test_silence_is_flagged_by_volume():
    m = fit(parse_lines(healthy(T0, 300)))
    t1 = T0 + timedelta(hours=1)
    logs = healthy(t1, 60) + healthy(t1 + timedelta(seconds=60), 30, rate=1)  # traffic collapses
    _, verdicts = detect_incidents(m, parse_lines(logs), "run2", end=t1 + timedelta(seconds=150))
    assert [v.reasons for v in verdicts if v.flagged][0] == ("volume",)
    assert verdicts[-1].n_lines == 0 and verdicts[-1].flagged  # nothing logged at all


def test_window_ids_are_unique_per_prefix():
    m = fit(parse_lines(healthy(T0, 300)))
    t1 = T0 + timedelta(hours=1)
    logs = healthy(t1, 60) + [
        line(t1 + timedelta(seconds=10), "ERROR", "shop.cache", "redis get failed")
    ]
    logs.sort()
    a, _ = detect_incidents(m, parse_lines(logs), "run-a")
    b, _ = detect_incidents(m, parse_lines(logs), "run-b")
    assert a[0].incident_id != b[0].incident_id
