"""Entry point.

    python -m ecl_inventory                      # start the desktop app
    python -m ecl_inventory dashboard            # start the separate EOS Dashboard app
    python -m ecl_inventory init-db --admin-user admin --admin-password '...'
    python -m ecl_inventory init-db --demo       # also load sample data
    python -m ecl_inventory setup-live --owner-url "postgresql://doadmin:...@host:25060/ecl_inventory"
    python -m ecl_inventory upgrade-db --owner-url "..."   # after installing a new version
    python -m ecl_inventory new-app-password --owner-url "..."   # e.g. after a lost laptop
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
        print("Sample users: " + ", ".join(u for u, _n, _r in seed.DEMO_STAFF)
              + f" (password: {seed.DEMO_PASSWORD})")
    return 0


def _setup_live(args: argparse.Namespace) -> int:
    from .live import setup_live

    owner = args.owner_url or getpass.getpass("Database owner connection URL: ")
    password = args.admin_password or getpass.getpass(f"Choose a password for app user '{args.admin_user}': ")
    url, app_pw = setup_live(owner, args.admin_user, password, args.app_password, args.demo,
                             progress=lambda msg: print(msg, flush=True))
    safe = url.replace(app_pw, "*****")
    print("\nLive database ready.")
    print(f"  App sign-in: {args.admin_user} (the password you chose)")
    print(f"  Connection for staff PCs (enter in 'Connection...' on the sign-in screen):\n    {safe}")
    if not args.app_password:
        print("  Database password for user ecl_app (copy it exactly, no spaces):")
        print(f"\n      {app_pw}\n")
        print("  Store this password safely (password manager). It is not shown again.")
    if args.write_config:
        from .config import save_database_url
        save_database_url(url)
        print("  Saved as this PC's connection.")
    return 0


def _new_app_password(args: argparse.Namespace) -> int:
    from .live import new_app_password

    owner = args.owner_url or getpass.getpass("Database owner connection URL: ")
    url, pw = new_app_password(owner, args.app_password)
    print("The staff login (ecl_app) has a new password. The old one no longer works.")
    print(f"  New connection for staff PCs:\n    {url.replace(pw, '*****')}")
    print("  New database password for ecl_app (copy it exactly, no spaces):")
    print(f"\n      {pw}\n")
    print("  On every PC: sign-in screen > Connection... > enter the new password.")
    if args.write_config:
        from .config import save_database_url
        save_database_url(url)
        print("  Saved as this PC's connection.")
    return 0


def _upgrade(args: argparse.Namespace) -> int:
    from .live import upgrade_live

    owner = args.owner_url or getpass.getpass("Database owner connection URL: ")
    before, after = upgrade_live(owner)
    if before is None:
        print(f"Created the database tables (version {after}). Run setup-live or init-db to add the first Admin.")
    elif before != after:
        print(f"Database schema upgraded from version {before} to {after}.")
    else:
        print(f"Database schema is already at version {after}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ecl_inventory")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("init-db", help="create tables and the first admin user")
    p.add_argument("--database-url", help="override the configured database URL")
    p.add_argument("--admin-user", default="admin")
    p.add_argument("--admin-password")
    p.add_argument("--demo", action="store_true", help="load sample products, customers and orders")
    p = sub.add_parser("setup-live", help="prepare an empty cloud PostgreSQL database")
    p.add_argument("--owner-url", help="owner/admin connection URL from your database provider")
    p.add_argument("--admin-user", default="admin", help="first Admin login for the app")
    p.add_argument("--admin-password")
    p.add_argument("--app-password", help="password for the restricted ecl_app login (random if omitted)")
    p.add_argument("--demo", action="store_true", help="also load sample data (for a trial only)")
    p.add_argument("--write-config", action="store_true", help="use the new database on this PC")
    sub.add_parser("dashboard", help="start the read-only EOS Dashboard app (Managers/Admins)")
    p = sub.add_parser("upgrade-db", help="upgrade the database after installing a new version")
    p.add_argument("--owner-url", help="owner/admin connection URL (or a sqlite: URL)")
    p = sub.add_parser("new-app-password", help="give the staff database login a new password")
    p.add_argument("--owner-url", help="owner/admin connection URL")
    p.add_argument("--app-password", help="the new password (random if omitted)")
    p.add_argument("--write-config", action="store_true", help="use the new password on this PC")
    args = parser.parse_args(argv)

    if args.cmd == "init-db":
        return _init_db(args)
    if args.cmd == "setup-live":
        return _setup_live(args)
    if args.cmd == "upgrade-db":
        return _upgrade(args)
    if args.cmd == "new-app-password":
        return _new_app_password(args)
    if args.cmd == "dashboard":
        from .ui.dashboard_app import run as run_dashboard
        return run_dashboard()
    from .ui.app import run

    return run()


if __name__ == "__main__":
    sys.exit(main())
