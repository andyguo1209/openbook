"""OpenBook management commands."""

from __future__ import annotations

import argparse
import getpass
import sys
import uuid

from sqlalchemy import select

from database import SessionLocal, initialize_database
from models import User
from security import hash_password


def create_admin(username: str, display_name: str, password: str) -> int:
    initialize_database()
    normalized = username.strip().lower()
    if len(normalized) < 3 or len(password) < 10:
        print("Username must contain at least 3 characters and password at least 10.", file=sys.stderr)
        return 2
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.username == normalized)):
            print("That username already exists.", file=sys.stderr)
            return 2
        db.add(User(
            id=str(uuid.uuid4()),
            username=normalized,
            display_name=display_name.strip() or normalized,
            password_hash=hash_password(password),
            role="admin",
            status="active",
            must_change_password=False,
        ))
        db.commit()
    print(f"Created administrator: {normalized}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage OpenBook")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-admin", help="Create the first administrator")
    create.add_argument("username")
    create.add_argument("--display-name", default="Administrator")
    create.add_argument("--password", help="Avoid this flag in shared shell history")
    args = parser.parse_args()
    if args.command == "create-admin":
        password = args.password or getpass.getpass("Password: ")
        return create_admin(args.username, args.display_name, password)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
