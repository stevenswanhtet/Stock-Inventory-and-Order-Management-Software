"""Database engine and session handling."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_database_url

_engine: Engine | None = None
_SessionFactory: sessionmaker | None = None
_url: str | None = None


def make_engine(url: str, read_only: bool = False) -> Engine:
    """``read_only``: every transaction refuses writes (used by the EOS Dashboard app).

    Works directly against PostgreSQL and through a connection pooler in transaction mode
    (e.g. a DigitalOcean connection pool): no server-side prepared statements, no session
    settings, and at most a few connections per PC."""
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Give up after 10 s instead of hanging when the internet is down.
        kwargs["connect_args"] = {"connect_timeout": 10, "application_name": "EucalyptusInventory",
                                  "prepare_threshold": None}
        kwargs.update(pool_size=2, max_overflow=3, pool_recycle=1800)
    engine = create_engine(url, **kwargs)
    if read_only and not url.startswith("sqlite"):
        @event.listens_for(engine, "begin")
        def _read_only(conn):  # pragma: no cover - PostgreSQL only
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            if read_only:
                cur.execute("PRAGMA query_only=ON")
            cur.close()
    return engine


def init_engine(url: str | None = None, read_only: bool = False) -> Engine:
    """(Re)initialise the global engine. Called at start-up and in tests."""
    global _engine, _SessionFactory, _url
    if _engine is not None:
        _engine.dispose()
    _url = url or get_database_url()
    _engine = make_engine(_url, read_only)
    _SessionFactory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def set_read_only() -> None:
    """Reconnect to the same database with writes refused."""
    init_engine(_url, read_only=True)


def get_engine() -> Engine:
    if _engine is None:
        init_engine()
    assert _engine is not None
    return _engine


# Bump when the schema changes, and add an upgrade step to ``_UPGRADES``.
SCHEMA_VERSION = 5


class SchemaMismatch(RuntimeError):
    pass


def _set_version(conn, version: int) -> None:
    from .models import SchemaInfo

    conn.execute(SchemaInfo.__table__.delete())
    conn.execute(SchemaInfo.__table__.insert().values(id=1, version=version))


def create_schema() -> None:
    """Create all tables on an empty database and stamp the schema version."""
    from .models import Base

    engine = get_engine()
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        if database_version(conn) is None:
            _set_version(conn, SCHEMA_VERSION)


def database_version(conn=None) -> int | None:
    from sqlalchemy import inspect, select

    from .models import SchemaInfo

    def read(c):
        insp = inspect(c)
        if not insp.has_table("schema_info"):
            # Databases made by the first release had no version table.
            return 1 if insp.has_table("users") else None
        return c.execute(select(SchemaInfo.version)).scalar()
    if conn is not None:
        return read(conn)
    with get_engine().connect() as c:
        return read(c)


def _add_column(conn, table: str, column: str, ddl: str) -> None:
    """Add a column unless it is already there (so an upgrade can safely run twice)."""
    from sqlalchemy import inspect, text

    if column not in {c["name"] for c in inspect(conn).get_columns(table)}:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def _upgrade_to_2(conn) -> None:
    """Departments and salesperson tracking; cost captured on invoice lines."""
    from sqlalchemy import inspect, text

    insp = inspect(conn)

    def add(table: str, column: str, ddl: str) -> None:
        _add_column(conn, table, column, ddl)
    for table in ("sales_orders", "invoices"):
        add(table, "department_id", "INTEGER REFERENCES departments(id)")
        add(table, "salesperson_id", "INTEGER REFERENCES users(id)")
    if "unit_cost" not in {c["name"] for c in insp.get_columns("invoice_lines")}:
        add("invoice_lines", "unit_cost", "NUMERIC(16, 2) NOT NULL DEFAULT 0")
        # Best available estimate of cost for past sales: the product's cost price.
        conn.execute(text("UPDATE invoice_lines SET unit_cost = COALESCE((SELECT p.cost_price FROM "
                          "products p WHERE p.id = invoice_lines.product_id), 0)"))
    # Existing sales were made by whoever entered them.
    conn.execute(text("UPDATE sales_orders SET salesperson_id = created_by_id WHERE salesperson_id IS NULL"))
    conn.execute(text("UPDATE invoices SET salesperson_id = (SELECT o.salesperson_id FROM sales_orders o "
                      "WHERE o.id = invoices.order_id) WHERE salesperson_id IS NULL"))
    if not conn.execute(text("SELECT COUNT(*) FROM departments")).scalar():
        from .seed import DEPARTMENTS
        for code, name in DEPARTMENTS:
            conn.execute(text("INSERT INTO departments (code, name, active) VALUES (:c, :n, :a)"),
                         {"c": code, "n": name, "a": True})


def _upgrade_to_3(conn) -> None:
    """Training (practice) database flag."""
    _add_column(conn, "company_settings", "training_mode", "BOOLEAN NOT NULL DEFAULT FALSE")


def _upgrade_to_4(conn) -> None:
    """Whole-order / whole-invoice discounts and the Sales staff discount limit."""
    def add(table: str, column: str, ddl: str) -> None:
        _add_column(conn, table, column, ddl)
    add("company_settings", "max_sales_discount_pct", "INTEGER NOT NULL DEFAULT 100")
    add("sales_orders", "extra_discount_type", "VARCHAR(10) NOT NULL DEFAULT ''")
    add("sales_orders", "extra_discount_value", "NUMERIC(16, 2) NOT NULL DEFAULT 0")
    add("sales_orders", "discount_reason", "VARCHAR(120) NOT NULL DEFAULT ''")
    add("invoices", "extra_discount", "NUMERIC(16, 2) NOT NULL DEFAULT 0")
    add("invoices", "discount_reason", "VARCHAR(120) NOT NULL DEFAULT ''")
    add("invoice_lines", "extra_discount", "NUMERIC(16, 2) NOT NULL DEFAULT 0")


def _upgrade_to_5(conn) -> None:
    """Version 0.2: departments for users, sign-in lock, Burmese invoices, MMQR, stock on hold,
    voided payments, cancelled invoices, purchase orders closed short. New tables (attachments,
    supplier returns) are created by ``create_all``."""
    from sqlalchemy import text

    pg = conn.dialect.name == "postgresql"

    def add(table: str, column: str, ddl: str) -> None:
        _add_column(conn, table, column, ddl)
    add("users", "department_id", "INTEGER REFERENCES departments(id)")
    add("users", "failed_logins", "INTEGER NOT NULL DEFAULT 0")
    add("users", "locked_until", "TIMESTAMP")
    add("company_settings", "address_my", "TEXT NOT NULL DEFAULT ''")
    add("company_settings", "mmqr_png", "BYTEA" if pg else "BLOB")
    add("customers", "invoice_language", "VARCHAR(5) NOT NULL DEFAULT 'en'")
    add("stock_levels", "held", "INTEGER NOT NULL DEFAULT 0")
    add("purchase_orders", "close_reason", "VARCHAR(200) NOT NULL DEFAULT ''")
    add("payments", "voided", "BOOLEAN NOT NULL DEFAULT FALSE")
    add("payments", "voided_at", "TIMESTAMP")
    add("payments", "voided_by_id", "INTEGER REFERENCES users(id)")
    add("payments", "void_reason", "VARCHAR(200) NOT NULL DEFAULT ''")
    add("invoices", "cancelled_at", "TIMESTAMP")
    add("invoices", "cancelled_by_id", "INTEGER REFERENCES users(id)")
    add("invoices", "cancel_reason", "VARCHAR(200) NOT NULL DEFAULT ''")
    # Sales staff belong to the department they have sold for most.
    conn.execute(text(
        "UPDATE users SET department_id = (SELECT o.department_id FROM sales_orders o "
        "WHERE o.salesperson_id = users.id AND o.department_id IS NOT NULL "
        "GROUP BY o.department_id ORDER BY COUNT(*) DESC LIMIT 1) "
        "WHERE role = 'sales' AND department_id IS NULL"))


# version -> function(connection) that upgrades from version-1 to version.
_UPGRADES: dict = {2: _upgrade_to_2, 3: _upgrade_to_3, 4: _upgrade_to_4, 5: _upgrade_to_5}


def upgrade_schema() -> tuple[int | None, int]:
    """Bring an existing database up to SCHEMA_VERSION. Needs the owner login."""
    from .models import Base

    engine = get_engine()
    before = database_version()
    if before is not None and before > SCHEMA_VERSION:
        raise SchemaMismatch(f"Database is version {before}; this app only knows {SCHEMA_VERSION}.")
    Base.metadata.create_all(engine)            # adds any brand-new tables
    with engine.begin() as conn:
        v = before or SCHEMA_VERSION
        for target in range(v + 1, SCHEMA_VERSION + 1):
            _UPGRADES[target](conn)
        _set_version(conn, SCHEMA_VERSION)
    return before, SCHEMA_VERSION


def is_local_sqlite() -> bool:
    return get_engine().dialect.name == "sqlite"


def check_schema() -> None:
    """Raise SchemaMismatch with a user-friendly message if app and database disagree."""
    v = database_version()
    if v is None or v == SCHEMA_VERSION:
        return
    if v > SCHEMA_VERSION:
        raise SchemaMismatch("The database has been upgraded for a newer version of this app. "
                             "Please install the latest version.")
    raise SchemaMismatch("The database needs upgrading before this version of the app can use it. "
                         "Ask your administrator to run the database upgrade.")


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope: commit on success, roll back on any error."""
    if _SessionFactory is None:
        init_engine()
    assert _SessionFactory is not None
    session = _SessionFactory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
