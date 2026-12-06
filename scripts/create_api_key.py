"""Create (or revoke) an API key (C0).

    python scripts/create_api_key.py --name demo        # prints the new key ONCE
    python scripts/create_api_key.py --revoke 3         # revoke key id 3
    python scripts/create_api_key.py --list             # ids, names, status (never keys)

Only the SHA-256 hash is stored. If the printed key is lost, create a new one and revoke the old.
In Docker: docker compose exec api python scripts/create_api_key.py --name demo
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.security import generate_api_key, hash_api_key
from app.db.models import ApiKey
from app.db.session import get_sessionmaker


def create(name: str) -> tuple[int, str]:
    key = generate_api_key()
    with get_sessionmaker()() as db:
        row = ApiKey(name=name, key_hash=hash_api_key(key))
        db.add(row)
        db.commit()
        return row.id, key


def revoke(key_id: int) -> bool:
    with get_sessionmaker()() as db:
        row = db.get(ApiKey, key_id)
        if row is None:
            return False
        if row.revoked_at is None:
            row.revoked_at = datetime.now(UTC)
            db.commit()
        return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--name", help="label for a new key, e.g. 'demo' or 'hdfs-shipper'")
    group.add_argument("--revoke", type=int, metavar="ID", help="revoke the key with this id")
    group.add_argument("--list", action="store_true", help="list keys (no secrets)")
    args = ap.parse_args(argv)

    if args.name:
        key_id, key = create(args.name[:100])
        print(f"id={key_id} name={args.name[:100]}", file=sys.stderr)
        print("Store this key now; it cannot be shown again:", file=sys.stderr)
        print(key)  # stdout: only the key, so  KEY=$(python scripts/create_api_key.py ...)  works
        return 0
    if args.revoke is not None:
        ok = revoke(args.revoke)
        print("revoked" if ok else "no such key id", file=sys.stderr)
        return 0 if ok else 1
    with get_sessionmaker()() as db:
        for row in db.scalars(select(ApiKey).order_by(ApiKey.id)):
            status = "revoked" if row.revoked_at else "active"
            print(f"{row.id}\t{row.name}\t{status}\t{row.created_at:%Y-%m-%d %H:%M}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
