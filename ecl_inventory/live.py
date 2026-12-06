"""One-time setup and upgrades of the shared (live) PostgreSQL database.

Run by the administrator from one PC with the database *owner* login, e.g. the
``doadmin`` user a managed cloud database gives you:

    EucalyptusInventory.exe setup-live --owner-url "postgresql://doadmin:...@host:25060/ecl_inventory?sslmode=require"

It creates the tables, the first Admin user, the departments and warehouses, and a
restricted ``ecl_app`` login for the desktop app. Staff PCs only ever get the
``ecl_app`` login, which cannot change the database structure or rewrite history.
"""
from __future__ import annotations

import secrets
from urllib.parse import quote, urlsplit, urlunsplit

from sqlalchemy import text

APP_ROLE = "ecl_app"
APPEND_ONLY = ("audit_log", "stock_movements")


def normalise_url(url: str) -> str:
    """Accept the plain 'postgresql://' URL a cloud provider shows and use psycopg 3."""
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
    if url.startswith("postgresql+psycopg://") and "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def app_url(owner_url: str, password: str, user: str = APP_ROLE) -> str:
    """Same server and database as the owner URL, but logging in as the app role."""
    p = urlsplit(owner_url)
    host = p.hostname or ""
    netloc = f"{quote(user, safe='')}:{quote(password, safe='')}@{host}" + (f":{p.port}" if p.port else "")
    return urlunsplit((p.scheme, netloc, p.path, p.query, ""))


def grant_app_role(conn, password: str | None = None) -> None:
    """Create/refresh the restricted app login. Safe to run repeatedly."""
    exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if not exists:
        if not password:
            return
        conn.execute(text(f"CREATE ROLE {APP_ROLE} LOGIN"))
    if password:
        # Passwords can't be bound parameters in DDL; quote_literal escapes safely.
        lit = conn.execute(text("SELECT quote_literal(:p)"), {"p": password}).scalar()
        conn.execute(text(f"ALTER ROLE {APP_ROLE} PASSWORD {lit}"))
    dbname = conn.execute(text("SELECT current_database()")).scalar()
    conn.execute(text(f'GRANT CONNECT ON DATABASE "{dbname}" TO {APP_ROLE}'))
    conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}"))
    conn.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"))
    conn.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}"))
    # Regulatory records are append-only for the application.
    conn.execute(text(f"REVOKE UPDATE, DELETE, TRUNCATE ON {', '.join(APPEND_ONLY)} FROM {APP_ROLE}"))
    conn.execute(text(f"REVOKE CREATE ON SCHEMA public FROM {APP_ROLE}"))


def setup_live(owner_url: str, admin_user: str, admin_password: str, app_password: str | None = None,
               demo: bool = False) -> tuple[str, str]:
    """Prepare an empty cloud database. Returns (app connection URL, app password)."""
    from . import db, seed
    from .services.users import user_count

    owner_url = normalise_url(owner_url)
    engine = db.init_engine(owner_url)
    if engine.dialect.name != "postgresql":
        raise SystemExit("setup-live is for a PostgreSQL server.")
    db.create_schema()
    with db.session_scope() as s:
        if user_count(s):
            print("Users already exist: skipping the first Admin and standard setup.")
        else:
            admin = seed.bootstrap(s, admin_user, admin_password)
            if demo:
                seed.load_demo_data(s, admin)
    app_password = app_password or secrets.token_urlsafe(18)
    with engine.begin() as conn:
        grant_app_role(conn, app_password)
    return app_url(owner_url, app_password), app_password


def upgrade_live(owner_url: str) -> tuple[int | None, int]:
    from . import db

    engine = db.init_engine(normalise_url(owner_url))
    before_after = db.upgrade_schema()
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            grant_app_role(conn)       # new tables need the app's grants too
    return before_after
