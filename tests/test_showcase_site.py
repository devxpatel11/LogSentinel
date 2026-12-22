"""The static showcase copy of the home page (site/, deployed to Vercel by the owner).

No database needed: the home page reads nothing from it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.web import routes
from scripts import export_site

SITE = Path(__file__).resolve().parents[1] / "site"
APP_ONLY = ("/ui/overview", "/ui/incidents", "/ui/runbooks", "/ui/send", "/ui/login",
            "/ui/logout", "/docs", "/v1/")  # fmt: skip


def test_committed_site_matches_the_templates(tmp_path):
    """site/ is generated; if a template or the stylesheet changed, re-run export_site.py."""
    files = export_site.export(tmp_path)
    for f in files:
        rel = f.relative_to(tmp_path)
        committed = SITE / rel
        assert committed.exists(), f"site/{rel.as_posix()} missing: run scripts/export_site.py"
        assert committed.read_bytes() == f.read_bytes(), (
            f"site/{rel.as_posix()} is out of date: run scripts/export_site.py"
        )
    exported = {f.relative_to(tmp_path) for f in files}
    extra = {p.relative_to(SITE) for p in SITE.rglob("*") if p.is_file()} - exported
    assert not extra, f"files in site/ that the export does not write: {sorted(extra)}"


def test_showcase_page_is_safe_and_self_contained():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "<script" not in html
    assert not re.search(r"<[a-zA-Z][^>]*\sstyle=", html)
    assert not re.search(r"<[a-zA-Z][^>]*\son[a-z]+=", html)
    assert "<form" not in html and 'name="csrf"' not in html  # nothing to post on a static host
    links = re.findall(r'(?:href|src)="([^"]+)"', html)
    ids = set(re.findall(r'id="([^"]+)"', html))
    for link in links:
        assert not link.startswith(APP_ONLY), f"{link} only exists in the running app"
        if link.startswith(("https://", "#", "/#")) or link == "/":
            anchor = link.split("#", 1)[1] if "#" in link and not link.startswith("http") else ""
            assert not anchor or anchor in ids, f"{link}: no element with that id"
            continue
        assert link.startswith("/"), link
        assert (SITE / link.lstrip("/")).is_file(), f"{link} is not in site/"
    css = (SITE / "ui" / "static" / "style.css").read_text(encoding="utf-8")
    for url in re.findall(r'url\("([^"]+)"\)', css):
        assert (SITE / url.lstrip("/")).is_file(), f"{url} (from style.css) is not in site/"


def test_showcase_credits_the_builder_and_names_the_configured_models():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for link in ("https://github.com/devxpatel11", "https://linkedin.com/in/growyourbusinesswithdev",
                 "https://x.com/devxpatel11", "https://devxpatel.site"):  # fmt: skip
        assert f'href="{link}"' in html
    assert "For more such projects, check out my portfolio website" in html
    assert "topbar" not in html  # the bar above the header was removed at the owner's request
    assert "Built by devxpatel" in html and "Run it yourself" in html
    team = routes.llm_team()
    assert all(team[role] in html for role in ("scout", "detective", "judge"))


def test_vercel_config_sends_the_app_security_headers():
    cfg = json.loads((SITE / "vercel.json").read_text(encoding="utf-8"))
    (rule,) = cfg["headers"]
    assert rule["source"] == "/(.*)"
    sent = {h["key"]: h["value"] for h in rule["headers"]}
    assert sent["Content-Security-Policy"] == routes.CSP
    assert sent["X-Frame-Options"] == "DENY" and sent["X-Content-Type-Options"] == "nosniff"
