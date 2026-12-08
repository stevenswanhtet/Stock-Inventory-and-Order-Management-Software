"""Dashboard figures and reports."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..models import (Batch, Customer, Department, Invoice, InvoiceLine, Product, PurchaseOrder, SalesOrder,
                      StockLevel, User, Warehouse, invoice_counts, open_invoice)
from ..security import CurrentUser, Perm
from .common import get_settings, require, today
from .purchasing import POStatus
from .sales import SOStatus


@dataclass
class Dashboard:
    low_stock: int = 0
    expiring_soon: int = 0
    expired_on_hand: int = 0
    orders_awaiting_approval: int = 0
    orders_to_pick: int = 0
    orders_to_dispatch: int = 0
    orders_to_invoice: int = 0
    pos_awaiting_approval: int = 0
    pos_to_receive: int = 0
    outstanding_total: Decimal | None = None
    overdue_total: Decimal | None = None
    overdue_count: int = 0


def _count_status(session: Session, model, *statuses: str) -> int:
    return session.scalar(select(func.count(model.id)).where(model.status.in_(statuses))) or 0


def dashboard(session: Session, user: CurrentUser) -> Dashboard:
    d = Dashboard()
    settings = get_settings(session)
    t = today()
    if user.can(Perm.VIEW_STOCK):
        d.low_stock = len(low_stock(session, user))
        d.expiring_soon = session.scalar(
            select(func.count(StockLevel.id)).join(StockLevel.batch)
            .where(StockLevel.quantity > 0, Batch.expiry_date > t,
                   Batch.expiry_date <= t + dt.timedelta(days=settings.expiry_warning_days))) or 0
        d.expired_on_hand = session.scalar(
            select(func.count(StockLevel.id)).join(StockLevel.batch)
            .where(StockLevel.quantity > 0, Batch.expiry_date <= t)) or 0
    if user.can(Perm.VIEW_SALES_ORDERS):
        d.orders_awaiting_approval = _count_status(session, SalesOrder, SOStatus.DRAFT)
        d.orders_to_pick = _count_status(session, SalesOrder, SOStatus.APPROVED)
        d.orders_to_dispatch = _count_status(session, SalesOrder, SOStatus.PICKED)
        d.orders_to_invoice = _count_status(session, SalesOrder, SOStatus.DISPATCHED)
    if user.can(Perm.VIEW_PURCHASE_ORDERS):
        d.pos_awaiting_approval = _count_status(session, PurchaseOrder, POStatus.DRAFT)
        d.pos_to_receive = _count_status(session, PurchaseOrder, *POStatus.OPEN)
    if user.can(Perm.VIEW_INVOICES):
        owed = func.coalesce(func.sum(Invoice.total - Invoice.amount_paid), 0)
        d.outstanding_total = Decimal(session.scalar(select(owed).where(open_invoice())))
        d.overdue_total, d.overdue_count = session.execute(
            select(owed, func.count(Invoice.id)).where(open_invoice(), Invoice.due_date < t)).one()
        d.overdue_total = Decimal(d.overdue_total)
    return d


@dataclass
class ProductStock:
    product_id: int
    sku: str
    name: str
    unit: str
    reorder_level: int
    by_warehouse: dict[str, int] = field(default_factory=dict)
    reserved: int = 0
    held: int = 0
    value: Decimal = Decimal(0)
    # Free stock that can actually be sold: not reserved, not on hold, not expired and not
    # inside the minimum shelf life.
    sellable: int = 0

    @property
    def on_hand(self) -> int:
        return sum(self.by_warehouse.values())

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved - self.held


def stock_summary(session: Session, user: CurrentUser) -> tuple[list[str], list[ProductStock]]:
    """On-hand per product per warehouse, with cost valuation."""
    require(user, Perm.VIEW_STOCK_REPORTS)
    warehouses = [w.code for w in session.scalars(
        select(Warehouse).where(Warehouse.active.is_(True))
        .order_by(Warehouse.is_official.desc(), Warehouse.code))]
    products = {p.id: ProductStock(p.id, p.sku, p.display_name, p.unit, p.reorder_level)
                for p in session.scalars(select(Product).where(Product.active.is_(True))
                                         .order_by(Product.name))}
    from .inventory import sellable_cutoff
    cutoff = sellable_cutoff(session)
    rows = session.execute(
        select(Batch.product_id, Warehouse.code, StockLevel.quantity, StockLevel.reserved,
               StockLevel.held, Batch.unit_cost, Product.cost_price, Batch.expiry_date)
        .join(StockLevel.batch).join(Batch.product).join(StockLevel.warehouse)
        .where(StockLevel.quantity > 0))
    for pid, wcode, qty, reserved, held, cost, list_cost, expiry in rows:
        ps = products.get(pid)
        if ps is None:
            continue
        ps.by_warehouse[wcode] = ps.by_warehouse.get(wcode, 0) + qty
        ps.reserved += reserved
        ps.held += held or 0
        if expiry > cutoff:
            ps.sellable += qty - reserved - (held or 0)
        ps.value += (cost or list_cost or Decimal(0)) * qty   # batch cost, else product cost
    return warehouses, list(products.values())


def low_stock(session: Session, user: CurrentUser) -> list[ProductStock]:
    _, rows = stock_summary(session, user) if user.can(Perm.VIEW_STOCK_REPORTS) else ([], [])
    # Expired, short-dated and on-hold stock does not count: it cannot be sold.
    return [r for r in rows if r.reorder_level > 0 and r.sellable <= r.reorder_level]


@dataclass
class ReceivableRow:
    customer_id: int
    customer: str
    invoices: int = 0
    current: Decimal = Decimal(0)
    d1_30: Decimal = Decimal(0)
    d31_60: Decimal = Decimal(0)
    d61_90: Decimal = Decimal(0)
    d90_plus: Decimal = Decimal(0)

    @property
    def total(self) -> Decimal:
        return self.current + self.d1_30 + self.d31_60 + self.d61_90 + self.d90_plus


def aged_receivables(session: Session, user: CurrentUser,
                     as_of: dt.date | None = None) -> list[ReceivableRow]:
    require(user, Perm.VIEW_FINANCIAL_REPORTS)
    as_of = as_of or today()
    rows: dict[int, ReceivableRow] = {}
    invoices = session.scalars(select(Invoice).options(selectinload(Invoice.customer))
                               .where(open_invoice()))
    for inv in invoices:
        r = rows.setdefault(inv.customer_id, ReceivableRow(inv.customer_id, inv.customer.name))
        r.invoices += 1
        overdue = (as_of - inv.due_date).days
        bal = inv.balance
        if overdue <= 0:
            r.current += bal
        elif overdue <= 30:
            r.d1_30 += bal
        elif overdue <= 60:
            r.d31_60 += bal
        elif overdue <= 90:
            r.d61_90 += bal
        else:
            r.d90_plus += bal
    return sorted(rows.values(), key=lambda r: r.total, reverse=True)


@dataclass
class SalesRow:
    key: str
    name: str
    quantity: int = 0
    net: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)
    total: Decimal = Decimal(0)


def sales_by(session: Session, user: CurrentUser, start: dt.date, end: dt.date,
             group: str = "product", department_id: int | None = None,
             salesperson_id: int | None = None) -> list[SalesRow]:
    """Invoiced sales grouped by product, customer, salesperson or department.

    Users without VIEW_ALL_SALES (Sales staff) only ever see their own sales.
    """
    require(user, Perm.VIEW_SALES_PERFORMANCE)
    if not user.can(Perm.VIEW_ALL_SALES):
        salesperson_id = user.id
    q = (select(InvoiceLine, Invoice).join(InvoiceLine.invoice)
         .where(invoice_counts(), Invoice.issue_date >= start, Invoice.issue_date <= end))
    if department_id:
        q = q.where(Invoice.department_id == department_id)
    if salesperson_id:
        q = q.where(Invoice.salesperson_id == salesperson_id)
    out: dict[str, SalesRow] = {}
    cust_names = {c.id: (c.code, c.name) for c in session.scalars(select(Customer))}
    people = {u.id: (u.username, u.full_name) for u in session.scalars(select(User))}
    depts = {d.id: (d.code, d.name) for d in session.scalars(select(Department))}
    for line, inv in session.execute(q):
        if group == "customer":
            code, name = cust_names.get(inv.customer_id, ("?", inv.bill_to_name))
        elif group == "salesperson":
            code, name = people.get(inv.salesperson_id, ("-", "Unassigned"))
        elif group == "department":
            code, name = depts.get(inv.department_id, ("-", "Unassigned"))
        else:
            code, name = line.sku, line.description
        r = out.setdefault(code, SalesRow(code, name))
        r.quantity += line.quantity
        r.net += line.net_amount
        r.tax += line.tax_amount
        r.total += line.line_total
    return sorted(out.values(), key=lambda r: r.total, reverse=True)
