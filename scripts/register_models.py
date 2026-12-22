"""Register already-exported model artefacts from MODEL_DIR (Week 16 deployment).

    python scripts/register_models.py logreg:1 lstm:1 --activate

``ml/training/export_models.py`` writes ``models/registry/<name>/<version>/{model.bin,meta.json}``
on the training machine. In the production profile the database has no published port, so
registration runs INSIDE the worker container, which mounts the artefacts read-only:

    docker compose -f docker-compose.prod.yml --profile prod exec worker \
        python scripts/register_models.py logreg:1 --activate

Each artefact's SHA-256 is computed here and stored with the row; the worker checks it before
every load (docs/SECURITY.md, model artefacts). A version that is already registered is skipped
(and activated if --activate), so running the command twice is harmless.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.models import ModelVersion  # noqa: E402
from app.ml.registry import activate_version, register  # noqa: E402
from app.ml.serving import file_sha256  # noqa: E402


def parse(spec: str) -> tuple[str, int]:
    name, _, version = spec.partition(":")
    if not name or not version.isdigit():
        raise argparse.ArgumentTypeError(f"expected NAME:VERSION, got {spec!r}")
    return name, int(version)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("models", nargs="+", type=parse, metavar="NAME:VERSION")
    ap.add_argument("--activate", action="store_true")
    ap.add_argument("--model-dir", type=Path, default=None, help="default: MODEL_DIR setting")
    args = ap.parse_args(argv)
    model_dir = (args.model_dir or Path(get_settings().model_dir)).resolve()
    from app.db.session import get_sessionmaker

    with get_sessionmaker()() as db:
        for name, version in args.models:
            folder = model_dir / name / str(version)
            meta_path, artefact = folder / "meta.json", folder / "model.bin"
            if not (meta_path.exists() and artefact.exists()):
                print(f"missing {name} v{version}: expected {folder}/model.bin and meta.json")
                return 1
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            exists = db.scalar(select(ModelVersion).where(
                ModelVersion.name == name, ModelVersion.version == version))  # fmt: skip
            if exists is None:
                register(
                    db,
                    name=name,
                    version=version,
                    path=f"{name}/{version}",
                    artefact_sha256=file_sha256(artefact),
                    data_hash=meta["data_hash"],
                    metrics=meta.get("metrics", {}),
                    activate=args.activate,
                )
                print(f"registered {name} v{version}" + (" (active)" if args.activate else ""))
            else:
                if args.activate:
                    activate_version(db, name, version)
                print(f"{name} v{version} already registered" +
                      (" (activated)" if args.activate else ""))  # fmt: skip
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
