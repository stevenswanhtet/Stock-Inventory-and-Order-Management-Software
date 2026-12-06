"""Entry point.

    python -m ecl_inventory                      # start the desktop app
    python -m ecl_inventory init-db --admin-user admin --admin-password '...'
    python -m ecl_inventory init-db --demo       # also load sample data
"""
from __future__ import annotations

import argparse
import getpass
import sys


def _init_db(args: argparse.Namespace) -> int:
    from . import db, seed
    from .services.users import user_count

    if args.database_url:
        db.init_engine(args.database_url)
    db.create_schema()
    with db.session_scope() as s:
        if user_count(s):
            print("Database schema is up to date. Users already exist; nothing else to do.")
            return 0
        password = args.admin_password or getpass.getpass(f"Password for '{args.admin_user}': ")
        admin = seed.bootstrap(s, args.admin_user, password)
        if args.demo:
            seed.load_demo_data(s, admin)
    print(f"Database initialised. Admin user: {args.admin_user}")
    if args.demo:
        print(f"Demo users: manager / sales / warehouse (password: {seed.DEMO_PASSWORD})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ecl_inventory")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("init-db", help="create tables and the first admin user")
    p.add_argument("--database-url", help="override the configured database URL")
    p.add_argument("--admin-user", default="admin")
    p.add_argument("--admin-password")
    p.add_argument("--demo", action="store_true", help="load sample products, customers and orders")
    args = parser.parse_args(argv)

    if args.cmd == "init-db":
        return _init_db(args)
    from .ui.app import run

    return run()


if __name__ == "__main__":
    sys.exit(main())
