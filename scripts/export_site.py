"""Export the public home page as a static website (for Vercel or any static host).

    python scripts/export_site.py            # writes site/
    python scripts/export_site.py --out DIR

Only the explainer page is exported: the dashboard, the API, the workers, the database and the
AI models cannot run on a static host, so on the copy the "Open the dashboard" and "Log in"
buttons point to the source code and the "Try it yourself" steps instead.

The page is rendered from the same templates as /ui, so the copy never drifts from the app
(tests/test_showcase_site.py fails if site/ is out of date). Static files keep their /ui/static/
paths, so the stylesheet and its font urls need no rewriting. site/vercel.json sends the same
security headers as the app (no script, nothing from other sites, no framing).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.web import routes  # noqa: E402

STATIC_FILES = ("style.css", "favicon.svg")
FONT_SUFFIXES = (".woff2", ".txt", ".md")


def copy(src: Path, dst: Path) -> None:
    """Copy a file; text files are written with LF endings, whatever the checkout uses, so the
    export is byte-identical on Windows and Linux (site/ is kept LF by .gitattributes)."""
    data = src.read_bytes()
    if src.suffix != ".woff2":
        data = data.replace(b"\r\n", b"\n")
    dst.write_bytes(data)


def render_home() -> str:
    tpl = routes.env.get_template("home.html")
    return tpl.render(
        builder=routes.BUILDER,
        nav="home",
        root="/",
        showcase=True,
        signed_in=False,
        csrf=None,
        refresh=None,
        team=routes.llm_team(),
    )


def vercel_config() -> dict[str, object]:
    headers = [
        {"key": "Content-Security-Policy", "value": routes.CSP},
        {"key": "X-Frame-Options", "value": "DENY"},
        {"key": "X-Content-Type-Options", "value": "nosniff"},
        {"key": "Referrer-Policy", "value": "no-referrer"},
    ]
    return {
        "headers": [{"source": "/(.*)", "headers": headers}],
        # the app's address for this page is /ui; send old links to the copy's home
        "redirects": [{"source": "/ui", "destination": "/", "permanent": False}],
    }


def export(out: Path) -> list[Path]:
    """Write the site into out (replacing what export wrote before); return the files written."""
    static_src = Path(routes.__file__).parent / "static"
    static_dst = out / "ui" / "static"
    if static_dst.exists():
        shutil.rmtree(static_dst)
    (static_dst / "fonts").mkdir(parents=True)
    written = []
    index = out / "index.html"
    index.write_text(render_home(), encoding="utf-8", newline="\n")
    written.append(index)
    for name in STATIC_FILES:
        copy(static_src / name, static_dst / name)
        written.append(static_dst / name)
    for f in sorted((static_src / "fonts").iterdir()):
        if f.suffix in FONT_SUFFIXES:
            copy(f, static_dst / "fonts" / f.name)
            written.append(static_dst / "fonts" / f.name)
    cfg = out / "vercel.json"
    cfg.write_text(json.dumps(vercel_config(), indent=2) + "\n", encoding="utf-8", newline="\n")
    written.append(cfg)
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--out", type=Path, default=ROOT / "site", help="output folder (default: site/)"
    )
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    files = export(args.out)
    print(f"wrote {len(files)} files to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
