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
from sqlalchemy.exc import DBAPIError

APP_ROLE = "ecl_app"
APPEND_ONLY = ("audit_log", "stock_movements")
# Tables the app login may add to but not delete from; only the listed columns can change.
LOCKED = {
    "invoices": ("amount_paid", "cancelled_at", "cancelled_by_id", "cancel_reason"),
    "invoice_lines": (),
    "payments": ("voided", "voided_at", "voided_by_id", "void_reason"),
}


def normalise_url(url: str) -> str:
    """Accept the plain 'postgresql://' URL a cloud provider shows and use psycopg 3.

    Copy-paste leftovers are removed: spaces, quotes and the < > of an example such as
    ``"<postgresql://...>"``."""
    url = url.strip().strip("'\"").strip().strip("<>").strip()
    if "://" not in url:
        raise SystemExit("That does not look like a database connection address. It should start "
                         "with postgresql:// (copy it from your database provider's dashboard).")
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


def grant_app_role(conn, password: str | None = None) -> bool:
    """Create/refresh the restricted app login. Safe to run repeatedly.

    Returns False if the login already existed and the owner may not change its password, as
    happens when the provider's console created it (PostgreSQL 16+ only lets the role's creator
    do that). Its password is then the one the provider set."""
    exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if not exists:
        if not password:
            return True
        conn.execute(text(f"CREATE ROLE {APP_ROLE} LOGIN"))
    password_set = True
    if password:
        # Passwords can't be bound parameters in DDL; quote_literal escapes safely.
        lit = conn.execute(text("SELECT quote_literal(:p)"), {"p": password}).scalar()
        try:
            with conn.begin_nested():
                conn.execute(text(f"ALTER ROLE {APP_ROLE} PASSWORD {lit}"))
        except DBAPIError as exc:
            if not exists or getattr(exc.orig, "sqlstate", None) != "42501":   # insufficient privilege
                raise
            password_set = False
    dbname = conn.execute(text("SELECT current_database()")).scalar()
    conn.execute(text(f'GRANT CONNECT ON DATABASE "{dbname}" TO {APP_ROLE}'))
    conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}"))
    conn.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"))
    conn.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}"))
    # Regulatory records are append-only for the application.
    conn.execute(text(f"REVOKE UPDATE, DELETE, TRUNCATE ON {', '.join(APPEND_ONLY)} FROM {APP_ROLE}"))
    # Issued invoices and payments can never be deleted or rewritten: the app only records
    # payments against an invoice and voids payments entered in error.
    for table, columns in LOCKED.items():
        conn.execute(text(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM {APP_ROLE}"))
        if columns:
            conn.execute(text(f"GRANT UPDATE ({', '.join(columns)}) ON {table} TO {APP_ROLE}"))
    conn.execute(text(f"REVOKE CREATE ON SCHEMA public FROM {APP_ROLE}"))
    install_user_watch(conn)
    return password_set


def install_user_watch(conn) -> None:
    """Record every change to a user's role, password, department or active flag in the audit
    log, however it is made. Changes made outside the app (e.g. with a database tool and the
    app's login) then still show in the Audit Log, marked 'database'."""
    conn.execute(text("""
CREATE OR REPLACE FUNCTION ecl_watch_users() RETURNS trigger AS $$
DECLARE changes text := '';
BEGIN
  IF NEW.role IS DISTINCT FROM OLD.role THEN changes := changes || 'role ' || OLD.role || ' -> ' || NEW.role || '; '; END IF;
  IF NEW.password_hash IS DISTINCT FROM OLD.password_hash THEN changes := changes || 'password changed; '; END IF;
  IF NEW.active IS DISTINCT FROM OLD.active THEN changes := changes || CASE WHEN NEW.active THEN 'enabled; ' ELSE 'disabled; ' END; END IF;
  IF NEW.department_id IS DISTINCT FROM OLD.department_id THEN changes := changes || 'department changed; '; END IF;
  IF changes <> '' THEN
    INSERT INTO audit_log (timestamp, user_id, action, entity, entity_id, details)
    VALUES (now() AT TIME ZONE 'UTC', NULL, 'database', 'user', NEW.id,
            NEW.username || ': ' || changes || 'by database login ' || session_user ||
            COALESCE(' (' || NULLIF(current_setting('application_name', true), '') || ')', ''));
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql"""))
    conn.execute(text("DROP TRIGGER IF EXISTS ecl_watch_users ON users"))
    conn.execute(text("CREATE TRIGGER ecl_watch_users AFTER UPDATE ON users "
                      "FOR EACH ROW EXECUTE FUNCTION ecl_watch_users()"))


def setup_live(owner_url: str, admin_user: str, admin_password: str, app_password: str | None = None,
               demo: bool = False, progress=print) -> tuple[str, str]:
    """Prepare an empty cloud database. Returns (app connection URL, app password)."""
    from . import db, seed
    from .services.users import user_count

    owner_url = normalise_url(owner_url)
    engine = db.init_engine(owner_url)
    if engine.dialect.name != "postgresql":
        raise SystemExit("setup-live is for a PostgreSQL server.")
    progress("Connecting and creating the tables...")
    db.create_schema()
    with db.session_scope() as s:
        if user_count(s):
            progress("Users already exist: skipping the first Admin and standard setup.")
        else:
            admin = seed.bootstrap(s, admin_user, admin_password)
            if demo:
                progress("Adding the sample data. Over the internet this takes 10-30 minutes; "
                         "it is saved in one go at the end.")
                seed.load_demo_data(s, admin, progress=progress)
                progress("Saving...")
    progress("Creating the restricted login for staff PCs...")
    app_password = app_password or secrets.token_urlsafe(18)
    with engine.begin() as conn:
        if not grant_app_role(conn, app_password):
            progress(f"Note: {APP_ROLE} already exists and this login may not change its password. "
                     f"Staff PCs must use the password your provider shows for {APP_ROLE}.")
    return app_url(owner_url, app_password), app_password


def new_app_password(owner_url: str, app_password: str | None = None) -> tuple[str, str]:
    """Give the ``ecl_app`` login a new password (e.g. after a laptop with the app is lost).
    Every PC then needs the new connection. Returns (app connection URL, new password)."""
    from . import db

    owner_url = normalise_url(owner_url)
    engine = db.init_engine(owner_url)
    if engine.dialect.name != "postgresql":
        raise SystemExit("new-app-password is for a PostgreSQL server.")
    app_password = app_password or secrets.token_urlsafe(18)
    with engine.begin() as conn:
        if not grant_app_role(conn, app_password):
            raise SystemExit(f"This login may not change the password of {APP_ROLE}. Reset it in your "
                             f"provider's console instead (DigitalOcean: Users & Databases, Reset password).")
    return app_url(owner_url, app_password), app_password


def upgrade_live(owner_url: str) -> tuple[int | None, int]:
    from . import db

    engine = db.init_engine(normalise_url(owner_url))
    before_after = db.upgrade_schema()
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            grant_app_role(conn)       # new tables need the app's grants too
    return before_after
