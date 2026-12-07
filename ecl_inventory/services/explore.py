"""Drill-down figures for the EOS Dashboard app: sales broken down per salesperson,
product, customer or department, with a detail view for any one of them, plus stock
per warehouse.

Same visibility rules as the meeting dashboard (``analytics``): sales figures need
VIEW_SALES_PERFORMANCE and are limited to the user's own sales without VIEW_ALL_SALES;
margins and stock values need VIEW_COSTS; stock needs VIEW_STOCK.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..models import (Batch, Customer, Department, Invoice, InvoiceLine, Product, StockLevel, User,
                      Warehouse)
from ..security import CurrentUser, Perm
from .analytics import Period, _month_start, make_period
from .common import NotFound, PermissionDenied, get_settings, require, today

Z = Decimal(0)
DIMS = ("salesperson", "product", "customer", "department")
DIM_LABEL = {"salesperson": "Salesperson", "product": "Product", "customer": "Customer",
             "department": "Department"}
UNASSIGNED = "Unassigned"


@dataclass(frozen=True)
class Scope:
    """What the figures are limited to. Built by ``scope()``, which applies the rules."""
    period: Period
    department_id: int | None
    salesperson_id: int | None
    show_costs: bool
    own_only: bool


def scope(user: CurrentUser, period_key: str = "this_month", start: dt.date | None = None,
          end: dt.date | None = None, department_id: int | None = None,
          salesperson_id: int | None = None) -> Scope:
    require(user, Perm.VIEW_SALES_PERFORMANCE)
    show_all = user.can(Perm.VIEW_ALL_SALES)
    if salesperson_id and not show_all and salesperson_id != user.id:
        raise PermissionDenied("You can only view your own sales figures.")
    if not show_all:
        salesperson_id = user.id
    return Scope(make_period(period_key, start, end), department_id, salesperson_id,
                 user.can(Perm.VIEW_COSTS), not show_all)


# -- raw facts ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Fact:
    date: dt.date
    invoice_id: int
    department: int | None
    salesperson: int | None
    customer: int
    product: int
    qty: int
    net: Decimal
    cost: Decimal


def _facts(session: Session, sc: Scope, first: dt.date, last: dt.date) -> list[Fact]:
    q = (select(Invoice.issue_date, Invoice.id, Invoice.department_id, Invoice.salesperson_id,
                Invoice.customer_id, InvoiceLine.product_id, InvoiceLine.quantity,
                InvoiceLine.net_amount, InvoiceLine.unit_cost)
         .join(InvoiceLine, InvoiceLine.invoice_id == Invoice.id)
         .where(Invoice.issue_date >= first, Invoice.issue_date <= last))
    if sc.department_id:
        q = q.where(Invoice.department_id == sc.department_id)
    if sc.salesperson_id:
        q = q.where(Invoice.salesperson_id == sc.salesperson_id)
    return [Fact(d, i, dp, sp, c, p, int(qn), net or Z, (uc or Z) * int(qn))
            for d, i, dp, sp, c, p, qn, net, uc in session.execute(q)]


def _scoped_invoices(sc: Scope):
    q = select(Invoice)
    if sc.department_id:
        q = q.where(Invoice.department_id == sc.department_id)
    if sc.salesperson_id:
        q = q.where(Invoice.salesperson_id == sc.salesperson_id)
    return q


def _key(f, dim: str):
    return getattr(f, dim)


def _names(session: Session, dim: str) -> dict:
    if dim == "salesperson":
        return {u.id: u.full_name for u in session.scalars(select(User))}
    if dim == "product":
        return {p.id: product_label(p) for p in session.scalars(select(Product))}
    if dim == "customer":
        return {c.id: c.name for c in session.scalars(select(Customer))}
    return {d.id: d.name for d in session.scalars(select(Department))}


def product_label(p: Product) -> str:
    return f"{p.name} {p.strength}".strip()


# -- breakdown ---------------------------------------------------------------------------

@dataclass
class Row:
    id: int | None
    name: str
    net: Decimal = Z
    prev: Decimal = Z
    qty: int = 0
    cost: Decimal = Z
    invoices: set = field(default_factory=set)
    customers: set = field(default_factory=set)
    products: set = field(default_factory=set)
    share: float = 0.0
    margin: Decimal | None = None
    outstanding: Decimal | None = None
    overdue: Decimal | None = None
    last_sale: dt.date | None = None

    @property
    def change_pct(self) -> float | None:
        if not self.prev:
            return None
        return float((self.net - self.prev) / self.prev * 100)

    @property
    def margin_pct(self) -> float | None:
        if self.margin is None or not self.net:
            return None
        return float(self.margin / self.net * 100)

    @property
    def invoice_count(self) -> int:
        return len(self.invoices)

    @property
    def avg_invoice(self) -> Decimal:
        return (self.net / len(self.invoices)) if self.invoices else Z


@dataclass
class Breakdown:
    dim: str
    period: Period
    rows: list[Row]
    total: Row
    show_costs: bool
    currency: str


def _add(r: Row, f: Fact) -> None:
    r.net += f.net
    r.qty += f.qty
    r.cost += f.cost
    r.invoices.add(f.invoice_id)
    r.customers.add(f.customer)
    r.products.add(f.product)
    if r.last_sale is None or f.date > r.last_sale:
        r.last_sale = f.date


def breakdown(session: Session, user: CurrentUser, dim: str, period_key: str = "this_month",
              start: dt.date | None = None, end: dt.date | None = None,
              department_id: int | None = None, salesperson_id: int | None = None) -> Breakdown:
    """One row per salesperson / product / customer / department with sales in the period
    (or the previous one), largest first."""
    if dim not in DIMS:
        raise ValueError(dim)
    sc = scope(user, period_key, start, end, department_id, salesperson_id)
    p = sc.period
    names = _names(session, dim)
    rows: dict = {}
    total = Row(None, "Total")

    def row(k) -> Row:
        if k not in rows:
            rows[k] = Row(k, names.get(k, UNASSIGNED) if k is not None else UNASSIGNED)
        return rows[k]

    for f in _facts(session, sc, p.prev_start, p.end):
        k = _key(f, dim)
        if p.start <= f.date <= p.end:
            _add(row(k), f)
            _add(total, f)
        elif p.prev_start <= f.date <= p.prev_end:
            row(k).prev += f.net
            total.prev += f.net
    if dim != "product":                                   # money owed, as of today
        t = today()
        for inv in session.scalars(_scoped_invoices(sc).where(Invoice.total > Invoice.amount_paid)):
            k = {"salesperson": inv.salesperson_id, "customer": inv.customer_id,
                 "department": inv.department_id}[dim]
            for r in (row(k), total):
                r.outstanding = (r.outstanding or Z) + inv.balance
                if inv.due_date < t:
                    r.overdue = (r.overdue or Z) + inv.balance
    for r in list(rows.values()) + [total]:
        if sc.show_costs:
            r.margin = r.net - r.cost
        r.share = float(r.net / total.net * 100) if total.net else 0.0
    ordered = sorted(rows.values(), key=lambda r: (r.net, r.outstanding or Z, r.prev), reverse=True)
    return Breakdown(dim, p, ordered, total, sc.show_costs, get_settings(session).currency_code)


# -- detail ------------------------------------------------------------------------------

@dataclass
class InvoiceRow:
    id: int
    number: str
    date: dt.date
    customer: str
    salesperson: str
    department: str
    net: Decimal                  # for a product: that product's lines only
    total: Decimal
    balance: Decimal
    status: str


@dataclass
class StockRow:
    warehouse: str
    batch_no: str
    expiry: dt.date
    qty: int
    value: Decimal | None


@dataclass
class Detail:
    dim: str
    id: int | None
    name: str
    info: str
    period: Period
    row: Row
    months: list[str]
    trend: list[Decimal]
    trend_qty: list[int]
    splits: dict[str, list[tuple[int | None, str, Decimal]]]
    invoices: list[InvoiceRow]
    ageing: list[tuple[str, Decimal]]
    stock: list[StockRow]
    show_costs: bool
    currency: str
    # previous-period net sales for each split entry: {dim: {key: amount}}
    split_prev: dict = field(default_factory=dict)


AGE_BUCKETS = ("Not due", "1-30 days", "31-60 days", "61-90 days", "90+ days")


def age_bucket(days_late: int) -> str:
    return ("Not due" if days_late <= 0 else "1-30 days" if days_late <= 30 else "31-60 days"
            if days_late <= 60 else "61-90 days" if days_late <= 90 else "90+ days")


def _info(session: Session, dim: str, key) -> tuple[str, str]:
    if key is None:
        return UNASSIGNED, "Sales not credited to anyone" if dim == "salesperson" else \
            "Sales recorded before departments were set up"
    obj = session.get({"salesperson": User, "product": Product, "customer": Customer,
                       "department": Department}[dim], key)
    if obj is None:
        raise NotFound(f"{DIM_LABEL[dim]} not found.")
    if dim == "salesperson":
        from ..security import Role
        try:
            role = Role(obj.role).label
        except ValueError:
            role = obj.role
        return obj.full_name, f"{role} · username {obj.username}" + ("" if obj.active else " · inactive")
    if dim == "product":
        bits = [obj.sku, obj.category, obj.dosage_form, obj.pack_size and f"pack {obj.pack_size}",
                obj.manufacturer]
        return product_label(obj), " · ".join(b for b in bits if b)
    if dim == "customer":
        bits = [obj.code, obj.customer_type, obj.contact_person, obj.phone]
        return obj.name, " · ".join(b for b in bits if b)
    return obj.name, f"Code {obj.code}" + ("" if obj.active else " · inactive")


def detail(session: Session, user: CurrentUser, dim: str, key: int | None,
           period_key: str = "this_month", start: dt.date | None = None, end: dt.date | None = None,
           department_id: int | None = None, salesperson_id: int | None = None) -> Detail:
    """Everything about one salesperson / product / customer / department in scope."""
    if dim not in DIMS:
        raise ValueError(dim)
    sc = scope(user, period_key, start, end, department_id, salesperson_id)
    p = sc.period
    name, info = _info(session, dim, key)
    trend_start = _month_start(p.end, 11)
    facts = [f for f in _facts(session, sc, min(trend_start, p.prev_start), p.end) if _key(f, dim) == key]
    month_idx = {_month_start(p.end, 11 - i): i for i in range(12)}
    months = [m.strftime("%b %Y") for m in month_idx]
    trend, trend_qty = [Z] * 12, [0] * 12
    row = Row(key, name)
    split_sums = {d: defaultdict(lambda: Z) for d in DIMS if d != dim}
    split_prev = {d: defaultdict(lambda: Z) for d in DIMS if d != dim}
    in_period: dict[int, Decimal] = defaultdict(lambda: Z)
    for f in facts:
        if trend_start <= f.date <= p.end:
            i = month_idx[_month_start(f.date)]
            trend[i] += f.net
            trend_qty[i] += f.qty
        if p.start <= f.date <= p.end:
            _add(row, f)
            in_period[f.invoice_id] += f.net
            for d, sums in split_sums.items():
                sums[_key(f, d)] += f.net
        elif p.prev_start <= f.date <= p.prev_end:
            row.prev += f.net
            for d, sums in split_prev.items():
                sums[_key(f, d)] += f.net
    if sc.show_costs:
        row.margin = row.net - row.cost
    splits = {}
    for d, sums in split_sums.items():
        nm = _names(session, d)
        splits[d] = sorted(((k, nm.get(k, UNASSIGNED) if k is not None else UNASSIGNED, v)
                            for k, v in sums.items() if v), key=lambda t: t[2], reverse=True)

    t = today()
    invoices = []
    if in_period:
        for inv in session.scalars(select(Invoice).where(Invoice.id.in_(list(in_period)))
                                   .options(joinedload(Invoice.salesperson), joinedload(Invoice.department))
                                   .order_by(Invoice.issue_date.desc(), Invoice.id.desc())):
            invoices.append(InvoiceRow(inv.id, inv.number, inv.issue_date, inv.bill_to_name,
                                       inv.salesperson.full_name if inv.salesperson else UNASSIGNED,
                                       inv.department.name if inv.department else UNASSIGNED,
                                       in_period[inv.id], inv.total, inv.balance, inv.status_on(t)))

    ageing: list[tuple[str, Decimal]] = []
    if dim != "product":
        col = {"salesperson": Invoice.salesperson_id, "customer": Invoice.customer_id,
               "department": Invoice.department_id}[dim]
        buckets = dict.fromkeys(AGE_BUCKETS, Z)
        q = _scoped_invoices(sc).where(Invoice.total > Invoice.amount_paid)
        q = q.where(col.is_(None)) if key is None else q.where(col == key)
        for inv in session.scalars(q):
            buckets[age_bucket((t - inv.due_date).days)] += inv.balance
        ageing = list(buckets.items())
        row.outstanding = sum(buckets.values(), Z)
        row.overdue = row.outstanding - buckets["Not due"]

    stock_rows: list[StockRow] = []
    if dim == "product" and key is not None and user.can(Perm.VIEW_STOCK):
        for lvl in session.scalars(select(StockLevel).join(StockLevel.batch)
                                   .options(joinedload(StockLevel.batch), joinedload(StockLevel.warehouse))
                                   .where(Batch.product_id == key, StockLevel.quantity > 0)
                                   .order_by(Batch.expiry_date)):
            prod = lvl.batch.product
            unit = lvl.batch.unit_cost or prod.cost_price or Z
            stock_rows.append(StockRow(lvl.warehouse.label, lvl.batch.batch_no, lvl.batch.expiry_date,
                                       lvl.quantity, unit * lvl.quantity if sc.show_costs else None))
    return Detail(dim, key, name, info, p, row, months, trend, trend_qty, splits, invoices, ageing,
                  stock_rows, sc.show_costs, get_settings(session).currency_code,
                  {d: dict(v) for d, v in split_prev.items()})


def invoice_lines(session: Session, user: CurrentUser,
                  invoice_id: int) -> tuple[Invoice, list[InvoiceLine], str]:
    """One invoice and its lines, for the drill-down (sales staff: their own only)."""
    require(user, Perm.VIEW_SALES_PERFORMANCE)
    inv = session.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found.")
    if not user.can(Perm.VIEW_ALL_SALES) and inv.salesperson_id != user.id:
        raise PermissionDenied("You can only view your own sales.")
    salesperson = inv.salesperson.full_name if inv.salesperson else UNASSIGNED
    session.expunge(inv)
    lines = list(session.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == invoice_id)
                                 .order_by(InvoiceLine.position)))
    for ln in lines:
        session.expunge(ln)
    return inv, lines, salesperson


# -- warehouses --------------------------------------------------------------------------

@dataclass
class WarehouseRow:
    id: int
    name: str
    official: bool
    products: int = 0
    batches: int = 0
    units: int = 0
    value: Decimal | None = None
    expiring_value: Decimal | None = None
    expiring_batches: int = 0
    expired_batches: int = 0


@dataclass
class WarehouseProduct:
    product_id: int
    name: str
    units: int
    value: Decimal | None
    batches: int
    nearest_expiry: dt.date | None
    reorder_level: int


@dataclass
class WarehouseDetail:
    id: int
    name: str
    info: str
    products: list[WarehouseProduct]
    batches: list[tuple[str, str, dt.date, int, Decimal | None]]   # product, batch, expiry, qty, value
    warning_days: int
    show_costs: bool
    currency: str


def _levels(session: Session, warehouse_id: int | None = None):
    q = (select(StockLevel).join(StockLevel.batch)
         .options(joinedload(StockLevel.batch).joinedload(Batch.product), joinedload(StockLevel.warehouse))
         .where(StockLevel.quantity > 0))
    if warehouse_id:
        q = q.where(StockLevel.warehouse_id == warehouse_id)
    return session.scalars(q)


def warehouses(session: Session, user: CurrentUser) -> tuple[list[WarehouseRow], bool, str, int]:
    require(user, Perm.VIEW_STOCK)
    st = get_settings(session)
    costs = user.can(Perm.VIEW_COSTS)
    t = today()
    warn = t + dt.timedelta(days=st.expiry_warning_days)
    rows = {w.id: WarehouseRow(w.id, w.label, w.is_official, value=Z if costs else None,
                               expiring_value=Z if costs else None)
            for w in session.scalars(select(Warehouse).where(Warehouse.active.is_(True))
                                     .order_by(Warehouse.is_official.desc(), Warehouse.code))}
    prods: dict[int, set] = defaultdict(set)
    for lvl in _levels(session):
        r = rows.get(lvl.warehouse_id)
        if r is None:
            continue
        b = lvl.batch
        prods[r.id].add(b.product_id)
        r.batches += 1
        r.units += lvl.quantity
        amount = (b.unit_cost or b.product.cost_price or Z) * lvl.quantity
        if costs:
            r.value += amount
        if b.expiry_date < t:
            r.expired_batches += 1
        elif b.expiry_date <= warn:
            r.expiring_batches += 1
            if costs:
                r.expiring_value += amount
    for r in rows.values():
        r.products = len(prods[r.id])
    return list(rows.values()), costs, st.currency_code, st.expiry_warning_days


def warehouse_detail(session: Session, user: CurrentUser, warehouse_id: int) -> WarehouseDetail:
    require(user, Perm.VIEW_STOCK)
    w = session.get(Warehouse, warehouse_id)
    if w is None:
        raise NotFound("Warehouse not found.")
    st = get_settings(session)
    costs = user.can(Perm.VIEW_COSTS)
    by_prod: dict[int, WarehouseProduct] = {}
    batches = []
    for lvl in _levels(session, warehouse_id):
        b, prod = lvl.batch, lvl.batch.product
        amount = (b.unit_cost or prod.cost_price or Z) * lvl.quantity
        wp = by_prod.setdefault(prod.id, WarehouseProduct(prod.id, product_label(prod), 0,
                                                          Z if costs else None, 0, None, prod.reorder_level))
        wp.units += lvl.quantity
        wp.batches += 1
        if costs:
            wp.value += amount
        if wp.nearest_expiry is None or b.expiry_date < wp.nearest_expiry:
            wp.nearest_expiry = b.expiry_date
        batches.append((product_label(prod), b.batch_no, b.expiry_date, lvl.quantity,
                        amount if costs else None))
    batches.sort(key=lambda r: (r[2], r[0]))
    info = " · ".join(x for x in ["Official warehouse" if w.is_official else "", w.address or ""] if x)
    return WarehouseDetail(w.id, w.label, info,
                           sorted(by_prod.values(), key=lambda r: (r.value or r.units), reverse=True),
                           batches, st.expiry_warning_days, costs, st.currency_code)


def row_key(k):
    """Table/chart key for an entity id: "unassigned" stands for sales with no salesperson
    or department, so it can't be mistaken for "nothing selected"."""
    return "unassigned" if k is None else k


def from_row_key(k):
    return None if k == "unassigned" else k
