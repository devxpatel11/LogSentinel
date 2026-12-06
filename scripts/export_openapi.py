"""Write the OpenAPI contract to docs/openapi.json (C4). Re-run after any API change.

python scripts/export_openapi.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    # The contract does not depend on real infrastructure; placeholders let this run anywhere.
    os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://x:x@localhost/x")
    os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
    from app.main import create_app

    spec = create_app().openapi()
    out = ROOT / "docs" / "openapi.json"
    out.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({len(spec['paths'])} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
