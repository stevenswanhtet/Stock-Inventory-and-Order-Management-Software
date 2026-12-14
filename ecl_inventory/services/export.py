"""Admin: export all data to one Excel workbook (one sheet per kind of data).

Reference data (products, customers, stock...) is always complete; orders, invoices, payments,
movements and the audit log can be limited to a date range. Links to other tables are written
as names (customer name, product, warehouse code...) instead of ID numbers.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from ..models import Base
from ..security import CurrentUser, Perm
from .common import require

MAX_ROWS = 1_048_575                       # Excel's limit per sheet, less the heading row
SKIP_COLUMNS = {"password_hash"}

# (sheet name, table, date column for the period filter, or (parent table, link column, date column))
SHEETS = [
    ("Products", "products", None),
    ("Customers", "customers", None),
    ("Suppliers", "suppliers", None),
    ("Warehouses", "warehouses", None),
    ("Departments", "departments", None),
    ("Users", "users", None),
    ("Batches", "batches", None),
    ("Stock by batch", "stock_levels", None),
    ("Customer orders", "sales_orders", "order_date"),
    ("Order lines", "sales_order_lines", ("sales_orders", "order_id", "order_date")),
    ("Invoices", "invoices", "issue_date"),
    ("Invoice lines", "invoice_lines", ("invoices", "invoice_id", "issue_date")),
    ("Payments", "payments", "payment_date"),
    ("Purchase orders", "purchase_orders", "order_date"),
    ("PO lines", "purchase_order_lines", ("purchase_orders", "order_id", "order_date")),
    ("Supplier returns", "supplier_returns", "return_date"),
    ("Supplier return lines", "supplier_return_lines", ("supplier_returns", "return_id", "return_date")),
    ("Stock movements", "stock_movements", "timestamp"),
    ("Audit log", "audit_log", "timestamp"),
]


def _labels(session: Session) -> dict[str, dict]:
    """id -> readable name for every table that others point to."""
    t = Base.metadata.tables

    def rows(name, *cols):
        tab = t[name]
        return session.execute(select(tab.c.id, *[tab.c[c] for c in cols])).all()
    products = {i: f"{sku} {name}" for i, sku, name in rows("products", "sku", "name")}
    return {
        "products": products,
        "customers": {i: n for i, n in rows("customers", "name")},
        "suppliers": {i: n for i, n in rows("suppliers", "name")},
        "warehouses": {i: c for i, c in rows("warehouses", "code")},
        "departments": {i: n for i, n in rows("departments", "name")},
        "users": {i: n or u for i, u, n in rows("users", "username", "full_name")},
        "batches": {i: f"{products.get(p, '?')} · batch {b}" for i, p, b in rows("batches", "product_id", "batch_no")},
        "sales_orders": {i: n for i, n in rows("sales_orders", "number")},
        "invoices": {i: n for i, n in rows("invoices", "number")},
        "purchase_orders": {i: n for i, n in rows("purchase_orders", "number")},
        "supplier_returns": {i: n for i, n in rows("supplier_returns", "number")},
    }


def _heading(col) -> str:
    name = col.name
    if col.foreign_keys and name.endswith("_id"):
        name = name[:-3]
    text = name.replace("_", " ").capitalize()
    if str(col.type).upper().startswith(("DATETIME", "TIMESTAMP")):
        text += " (UTC)"
    return text


def _cell(ws, v):
    """Dates and times shown as dates in Excel (not as numbers). Text is always text: a note
    starting with '=' never becomes a formula, and characters Excel cannot store are dropped."""
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)
        if v[:1] in ("=", "+", "-", "@"):
            c = WriteOnlyCell(ws, v)
            c.data_type = "s"
            return c
        return v
    if isinstance(v, dt.datetime):
        c = WriteOnlyCell(ws, v)
        c.number_format = "dd mmm yyyy hh:mm"
        return c
    if isinstance(v, dt.date):
        c = WriteOnlyCell(ws, v)
        c.number_format = "dd mmm yyyy"
        return c
    return v


def _utc_midnight(day: dt.date) -> dt.datetime:
    """Local midnight of ``day`` as the naive UTC time the database stores."""
    return (dt.datetime.combine(day, dt.time()).astimezone(dt.timezone.utc).replace(tzinfo=None))


def export_all(session: Session, user: CurrentUser, path: str | Path,
               start: dt.date | None = None, end: dt.date | None = None,
               progress: Callable[[str], None] | None = None) -> dict[str, int]:
    """Write the workbook; returns rows written per sheet. ``start``/``end`` limit dated data."""
    require(user, Perm.MANAGE_SETTINGS)
    labels = _labels(session)
    tables = Base.metadata.tables
    wb = Workbook(write_only=True)
    bold, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="01713E")
    counts: dict[str, int] = {}
    for title, name, dated in SHEETS:
        if progress:
            progress(title)
        tab: Table = tables[name]
        cols = [c for c in tab.columns if c.name not in SKIP_COLUMNS
                and not str(c.type).upper().startswith(("BLOB", "BYTEA", "LARGEBINARY"))]
        q = select(*cols).order_by(tab.c.id)
        if dated and (start or end):
            if isinstance(dated, tuple):
                parent, link, dcol = dated
                ptab = tables[parent]
                q = q.join(ptab, ptab.c.id == tab.c[link])
                dc = ptab.c[dcol]
            else:
                dc = tab.c[dated]
            if start:
                q = q.where(dc >= (_utc_midnight(start) if dc.name == "timestamp" else start))
            if end:
                nxt = end + dt.timedelta(days=1)
                q = q.where(dc < (_utc_midnight(nxt) if dc.name == "timestamp" else nxt))
        maps = []
        for c in cols:
            fk = next(iter(c.foreign_keys), None)
            maps.append(labels.get(fk.column.table.name) if fk else None)
        part, ws, n_sheet, total = 1, None, 0, 0

        def new_sheet(title=title, part=1, cols=cols):
            sheet = wb.create_sheet(title if part == 1 else f"{title} ({part})"[:31])
            head = []
            for c in cols:
                cell = WriteOnlyCell(sheet, _heading(c))
                cell.font, cell.fill = bold, fill
                head.append(cell)
            for i, c in enumerate(cols, 1):
                sheet.column_dimensions[get_column_letter(i)].width = 12 if c.name == "id" else 20
            sheet.append(head)
            sheet.freeze_panes = "A2"
            return sheet
        ws = new_sheet()
        for row in session.execute(q.execution_options(yield_per=2000)):
            if n_sheet == MAX_ROWS:
                part += 1
                ws, n_sheet = new_sheet(part=part), 0
            ws.append([_cell(ws, m.get(v, v) if m is not None and v is not None else v)
                       for v, m in zip(row, maps)])
            n_sheet += 1
            total += 1
        counts[title] = total
    wb.save(str(path))
    return counts
