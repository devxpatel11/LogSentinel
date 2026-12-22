"""Post-release frontend: the public home page, overview, live progress, runbook search and the
send-logs form. Needs Postgres and Redis (like tests/test_incidents_api.py, whose helpers it uses).

The security rules of the original interface still hold on every new page: no script at all,
no inline style (the Content-Security-Policy would block it), CSRF on every form, login on every
page except the home page.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.db.models import IncidentEvent
from app.web import routes
from tests.test_incidents_api import add_incident, csrf_of, login, seeded  # noqa: F401
from tests.test_rag_store import chunk, unit

STATIC = Path(routes.__file__).parent / "static" / "style.css"


def assert_safe_page(r) -> None:  # type: ignore[no-untyped-def]
    html = r.text
    assert "<script" not in html.replace("&lt;script", "")
    # only real tags count: escaped log text such as "&lt;img onerror=...&gt;" is harmless text
    assert not re.search(r"<[a-zA-Z][^>]*\sstyle=", html), "inline style (blocked by the CSP)"
    assert not re.search(r"<[a-zA-Z][^>]*\son[a-z]+=", html), "inline event handler"
    assert "script-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_home_page_is_public_and_credits_the_builder(seeded):  # noqa: F811
    api, _ = seeded
    r = api.client.get("/ui")
    assert r.status_code == 200
    assert_safe_page(r)
    html = r.text
    for section in (
        'id="problem"',
        'id="solve"',
        'id="how"',
        'id="team"',
        'id="trust"',
        'id="limits"',
        'id="try"',
        'id="builder"',
    ):
        assert section in html
    for link in ("https://github.com/devxpatel11", "https://linkedin.com/in/growyourbusinesswithdev",
                 "https://x.com/devxpatel11", "https://devxpatel.site"):  # fmt: skip
        assert f'href="{link}"' in html
    assert "For more such projects, check out my portfolio website" in html
    assert "devxpatel.site</a>" in html and "Built by devxpatel" in html
    assert 'target="_blank" rel="noopener noreferrer"' in html
    # the models named on the page are the configured ones, not a hard-coded list
    team = routes.llm_team()
    assert team["detective"] in html and team["judge"] in html and team["scout"] in html
    assert 'href="/ui/login"' in html and "Log out" not in html
    # the illustrated conversation quotes the hero's example lines by number: lines 6 and 10 are the
    # two blk_7128 warnings, so the page never points at the wrong line
    feed = re.search(r'<div class="feed">(.*?)</div></div>', html, re.S)
    assert feed
    lines = re.findall(r'<div class="ln[^"]*">(.*?)</div>', feed.group(1))[:12]
    assert "blk_7128" in lines[5] and "Connection reset" in lines[9]
    assert sum("blk_7128" in ln for ln in lines) == 2
    assert "Lines 6 and 10 matter most" in html and "not a real result" in html


def test_portfolio_link_is_in_every_footer_and_no_top_bar(seeded):  # noqa: F811
    # The owner asked for the portfolio bar above the header to go; the footer line stays.
    api, h = seeded
    pages = [api.client.get("/ui"), api.client.get("/ui/login")]
    login(api, h["X-API-Key"])
    pages += [api.client.get(path) for path in ("/ui/overview", "/ui/incidents", "/ui/send")]
    for r in pages:
        assert r.status_code == 200
        top, rest = r.text.split('<header class="site-header">')
        assert "topbar" not in r.text and "devxpatel.site" not in top
        footer = rest.split('<footer class="site-footer">')[1]
        assert "For more such projects, check out my portfolio website" in footer
        assert 'href="https://devxpatel.site"' in footer


def test_fonts_are_served_by_the_app_itself(seeded):  # noqa: F811
    api, _ = seeded
    css = api.client.get("/ui/static/style.css").text
    fonts = re.findall(r"url\(([^)]*)\)", css)
    assert fonts and all(re.fullmatch(r'"/ui/static/fonts/[a-z-]+\.woff2"', f) for f in fonts)
    for f in fonts:
        r = api.client.get(f.strip('"'))
        assert r.status_code == 200 and r.content[:4] == b"wOF2"
        assert r.headers["content-type"] == "font/woff2"
    folder = STATIC.parent / "fonts"
    for licence in ("OFL-PlusJakartaSans.txt", "OFL-JetBrainsMono.txt"):
        assert (folder / licence).exists()


def test_bare_address_opens_the_home_page(seeded):  # noqa: F811
    api, _ = seeded
    r = api.client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ui"


def test_signed_in_home_shows_the_app_menu(seeded):  # noqa: F811
    api, h = seeded
    r = login(api, h["X-API-Key"])
    assert r.headers["location"] == "/ui/overview"  # login lands on the overview
    html = api.client.get("/ui").text
    assert 'href="/ui/overview"' in html and "Log out" in html and 'name="csrf"' in html


@pytest.mark.parametrize("path", ["/ui/overview", "/ui/runbooks", "/ui/send"])
def test_new_pages_need_a_login(seeded, path):  # noqa: F811
    api, _ = seeded
    r = api.client.get(path, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ui/login"
    r = api.client.post("/ui/send", data={"lines": "x"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ui/login"


def test_overview_counts_what_is_in_the_database(seeded):  # noqa: F811
    api, h = seeded
    login(api, h["X-API-Key"])
    r = api.client.get("/ui/overview")
    assert r.status_code == 200
    assert_safe_page(r)
    html = r.text
    # seeded: 5 done incidents (dependency_failure, all with a supported cause, 91 s) + 1 fallback
    assert re.search(r'Incidents</div><div class="value">6<', html)
    assert re.search(r'Cause verified</div><div class="value">5<small> / 5<', html)
    assert "91 s" in html
    assert re.search(
        r"dependency failure</a>\s*<span class=\"track\"[^>]*><span class=\"fill w100\">", html
    )
    assert re.search(r"network</a>\s*<span class=\"track\"[^>]*><span class=\"fill w20\">", html)
    assert 'http-equiv="refresh"' not in html  # nothing pending or analysing
    add_incident(api, "inc-aaaaaaaaaac0", 1, status="analysing", llm_status=None,
                 hypotheses=None, verdicts=None, report_md=None)  # fmt: skip
    html = api.client.get("/ui/overview").text
    assert 'http-equiv="refresh" content="10"' in html and "analysing · AI working" in html


def test_live_progress_on_the_detail_page(seeded):  # noqa: F811
    api, h = seeded
    login(api, h["X-API-Key"])
    done = api.client.get("/ui/incidents/inc-aaaaaaaaaab0")
    assert_safe_page(done)
    assert done.text.count('<li class="done"') == 5 and 'http-equiv="refresh"' not in done.text

    add_incident(api, "inc-aaaaaaaaaac1", 1, status="analysing", llm_status=None,
                 hypotheses=None, verdicts=None, report_md=None)  # fmt: skip
    with api.sessions() as db:  # the trace so far: start -> TRIAGE -> ANALYSE
        db.add(IncidentEvent(incident_id="inc-aaaaaaaaaac1", seq=2, from_state="TRIAGE",
                             to_state="ANALYSE", detail={}))  # fmt: skip
        db.commit()
    html = api.client.get("/ui/incidents/inc-aaaaaaaaaac1").text
    assert re.findall(r'<li class="(\w+)" title="(\w+)', html) == [
        ("done", "TRIAGE"), ("now", "ANALYSE"), ("todo", "VERIFY"), ("todo", "REPORT"),
        ("todo", "DONE")]  # fmt: skip
    assert 'http-equiv="refresh" content="10"' in html and "still running" in html

    fb = api.client.get("/ui/incidents/inc-aaaaaaaaaaf0").text  # fallback after TRIAGE
    states = [s for s, _ in re.findall(r'<li class="(\w+)" title="(\w+)', fb)]
    assert states == ["stopped", "skipped", "skipped", "skipped", "skipped"]
    assert "could not be reached" in fb


def test_list_refreshes_only_while_work_is_in_progress(seeded):  # noqa: F811
    api, h = seeded
    login(api, h["X-API-Key"])
    assert 'http-equiv="refresh"' not in api.client.get("/ui/incidents").text
    add_incident(api, "inc-aaaaaaaaaac2", 1, status="pending", llm_status=None,
                 hypotheses=None, verdicts=None, report_md=None)  # fmt: skip
    r = api.client.get("/ui/incidents")
    assert_safe_page(r)
    assert (
        'http-equiv="refresh" content="10"' in r.text
        and '<span class="badge bad">pending' in r.text
    )


def test_runbook_search_page(seeded):  # noqa: F811
    from app.rag import store
    from app.rag.embed import EmbeddingError

    api, h = seeded
    login(api, h["X-API-Key"])
    r = api.client.get("/ui/runbooks")
    assert r.status_code == 200 and "Search the how-to guides" in r.text
    assert_safe_page(r)
    api.app.state.query_embedder = lambda q: unit((1, 1.0))
    assert "No runbooks are loaded yet" in api.client.get("/ui/runbooks?q=disk").text
    with api.sessions() as db:
        store.upsert_chunks(db, [chunk("a"), chunk("b")], [unit((0, 1.0)), unit((1, 1.0))], "hand")
        db.commit()
    html = api.client.get("/ui/runbooks", params={"q": "<b>disk</b> full"}).text
    assert html.index("title b") < html.index("title a")  # nearest first
    assert "fill w100" in html and "&lt;b&gt;disk&lt;/b&gt;" in html and "<b>disk</b>" not in html

    def down(q):  # type: ignore[no-untyped-def]
        raise EmbeddingError("down")

    api.app.state.query_embedder = down
    assert "embedding model is not reachable" in api.client.get("/ui/runbooks?q=disk").text


def test_send_page_stores_lines_through_the_ingest_rules(seeded):  # noqa: F811
    api, h = seeded
    login(api, h["X-API-Key"])
    form = api.client.get("/ui/send")
    assert_safe_page(form)
    token = csrf_of(form.text)
    body = {
        "source": "web-ui",
        "lines": "first line\r\n\r\n   \nsecond password=hunter2\n",
        "csrf": token,
    }
    assert api.client.post("/ui/send", data=body | {"csrf": "0" * 64}).status_code == 403
    assert api.count("log_events") == 0
    r = api.client.post("/ui/send", data=body, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ui/send?sent=2&source=web-ui"
    assert "Stored 2 line(s) as “web-ui”" in api.client.get(r.headers["location"]).text
    assert api.count("log_events") == 2 and api.count("ingest_batches") == 1
    with api.sessions() as db:
        from sqlalchemy import text

        lines = db.execute(text("SELECT raw_line FROM log_events ORDER BY id")).scalars().all()
    assert lines[0] == "first line" and "hunter2" not in lines[1]  # redacted like the API does
    # the same text again is a new batch (each submission is new), not a 409
    assert api.client.post("/ui/send", data=body, follow_redirects=False).status_code == 303
    assert api.count("ingest_batches") == 2


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"source": "web", "lines": " \n \n"}, "Paste at least one log line."),
        ({"source": "bad name!", "lines": "x"}, "The source name may use only letters"),
        (
            {"source": "web", "lines": "x" * 9000},
            "Not stored: Request body violates ingest limits.",
        ),
        ({"source": "web", "lines": "\n".join(["a"] * 1001)}, "send at most 1,000 at a time"),
    ],
)
def test_send_page_explains_refusals(seeded, data, message):  # noqa: F811
    api, h = seeded
    login(api, h["X-API-Key"])
    token = csrf_of(api.client.get("/ui/send").text)
    r = api.client.post("/ui/send", data=data | {"csrf": token})
    assert r.status_code == 422 and message in r.text
    assert api.count("log_events") == 0
    assert_safe_page(r)


def test_send_page_respects_the_rate_limit(seeded, monkeypatch):  # noqa: F811
    from app.core.ratelimit import Decision

    api, h = seeded
    login(api, h["X-API-Key"])
    token = csrf_of(api.client.get("/ui/send").text)
    monkeypatch.setattr(
        api.app.state.rate_limiter, "hit", lambda ident: Decision(False, 600, 0, 31)
    )
    r = api.client.post("/ui/send", data={"source": "web", "lines": "x", "csrf": token})
    assert r.status_code == 429 and "wait 31 s" in r.text and api.count("log_events") == 0


def test_bar_width_classes():
    assert [routes.pct(n, 10) for n in (0, 0.1, 1, 5, 10, 12)] == [0, 5, 10, 50, 100, 100]
    assert routes.pct(3, 0) == 0
    css = STATIC.read_text(encoding="utf-8")
    assert all(f".w{i} " in css for i in range(0, 101, 5))
    # nothing for the CSP to block: no @import, and url() only for the app's own font files
    assert "@import" not in css and "data:" not in css
    assert all(u.startswith('"/ui/static/fonts/') for u in re.findall(r"url\(([^)]*)\)", css))
    assert "prefers-reduced-motion" in css
