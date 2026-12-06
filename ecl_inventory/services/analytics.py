"""Figures for the meeting dashboard.

Visibility rules:
* Sales performance needs VIEW_SALES_PERFORMANCE. Without VIEW_ALL_SALES the figures
  are always limited to the user's own sales, whatever filter is requested.
* Margin and stock value need VIEW_COSTS.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..models import Batch, Department, Invoice, InvoiceLine, StockLevel, User, Warehouse
from ..security import CurrentUser, Perm
from .common import PermissionDenied, get_settings, today

PERIODS = [
    ("this_month", "This month"),
    ("last_month", "Last month"),
    ("this_quarter", "This quarter"),
    ("last_quarter", "Last quarter"),
    ("this_year", "This year"),
    ("last_12", "Last 12 months"),
]

Z = Decimal(0)


@dataclass
class Period:
    key: str
    label: str
    start: dt.date
    end: dt.date
    prev_start: dt.date
    prev_end: dt.date


def _month_start(d: dt.date, back: int = 0) -> dt.date:
    y, m = divmod(d.year * 12 + d.month - 1 - back, 12)
    return dt.date(y, m + 1, 1)


def _month_end(d: dt.date) -> dt.date:
    return _month_start(d, -1) - dt.timedelta(days=1)


def period(key: str, on: dt.date | None = None) -> Period:
    t = on or today()
    label = dict(PERIODS).get(key, key)
    if key == "last_month":
        s = _month_start(t, 1)
        e = _month_end(s)
        ps = _month_start(t, 2)
        return Period(key, label, s, e, ps, _month_end(ps))
    if key in ("this_quarter", "last_quarter"):
        qs = _month_start(t, (t.month - 1) % 3)
        if key == "last_quarter":
            qs = _month_start(qs, 3)
            e = _month_start(qs, -3) - dt.timedelta(days=1)
        else:
            e = t
        ps = _month_start(qs, 3)
        return Period(key, label, qs, e, ps, ps + (e - qs))
    if key == "this_year":
        s = dt.date(t.year, 1, 1)
        return Period(key, label, s, t, dt.date(t.year - 1, 1, 1),
                      dt.date(t.year - 1, t.month, min(t.day, 28)))
    if key == "last_12":
        s = _month_start(t, 11)
        return Period(key, label, s, t, _month_start(t, 23), s - dt.timedelta(days=1))
    s = _month_start(t)                                   # this_month
    ps = _month_start(t, 1)
    return Period("this_month", dict(PERIODS)["this_month"], s, t, ps,
                  min(ps + (t - s), _month_end(ps)))


def make_period(key: str, start: dt.date | None = None, end: dt.date | None = None) -> Period:
    """A named period, or ``custom`` from ``start`` to ``end`` compared with the same
    number of days just before it."""
    if key != "custom":
        return period(key)
    if not start or not end:
        raise ValueError("A custom period needs a start and an end date.")
    if end < start:
        start, end = end, start
    days = (end - start).days
    pe = start - dt.timedelta(days=1)
    return Period("custom", "Custom period", start, end, pe - dt.timedelta(days=days), pe)


@dataclass
class MeetingData:
    period: Period
    scope_label: str
    show_sales: bool
    show_all_sales: bool
    show_costs: bool
    currency: str
    departments: list[str] = field(default_factory=list)       # with sales in the trend
    colour_order: list[str] = field(default_factory=list)      # every department, fixed order
    net_sales: Decimal = Z
    prev_net_sales: Decimal = Z
    invoice_count: int = 0
    gross_margin: Decimal | None = None
    months: list[str] = field(default_factory=list)
    monthly: dict[str, list[Decimal]] = field(default_factory=dict)     # dept -> per month
    monthly_margin: list[Decimal] = field(default_factory=list)         # per month (costs only)
    monthly_invoices: list[int] = field(default_factory=list)           # per month
    month_open: bool = False             # last month of the trend is not finished yet
    mtd_label: str = ""                  # month of the period end, e.g. "December"
    mtd_prev_label: str = ""             # the month before it
    mtd: list[Decimal] = field(default_factory=list)       # cumulative net per day, to period end
    mtd_prev: list[Decimal] = field(default_factory=list)  # cumulative net per day, previous month
    expiring: list["ExpiringBatch"] = field(default_factory=list)       # soonest first
    by_salesperson: list[tuple[str, Decimal]] = field(default_factory=list)
    top_products: list[tuple[str, Decimal]] = field(default_factory=list)
    top_customers: list[tuple[str, Decimal]] = field(default_factory=list)
    stock_by_warehouse: list[tuple[str, Decimal]] = field(default_factory=list)
    stock_total: Decimal = Z
    expiring_value: Decimal = Z
    expiring_batches: int = 0
    ageing: list[tuple[str, Decimal]] = field(default_factory=list)
    outstanding: Decimal = Z
    overdue: Decimal = Z
    overdue_count: int = 0

    @property
    def change_pct(self) -> float | None:
        if not self.prev_net_sales:
            return None
        return float((self.net_sales - self.prev_net_sales) / self.prev_net_sales * 100)

    @property
    def margin_pct(self) -> float | None:
        if self.gross_margin is None or not self.net_sales:
            return None
        return float(self.gross_margin / self.net_sales * 100)


@dataclass
class ExpiringBatch:
    product: str
    batch_no: str
    warehouse_id: int
    warehouse: str          # code
    quantity: int
    days_left: int
    value: Decimal | None   # at cost, when the user may see costs


def _top(d: dict[str, Decimal], n: int) -> list[tuple[str, Decimal]]:
    return sorted(((k, v) for k, v in d.items() if v), key=lambda kv: kv[1], reverse=True)[:n]


def meeting_data(session: Session, user: CurrentUser, period_key: str = "this_month",
                 department_id: int | None = None, salesperson_id: int | None = None,
                 start: dt.date | None = None, end: dt.date | None = None) -> MeetingData:
    settings = get_settings(session)
    p = make_period(period_key, start, end)
    show_sales = user.can(Perm.VIEW_SALES_PERFORMANCE)
    show_all = user.can(Perm.VIEW_ALL_SALES)
    if salesperson_id and not show_all and salesperson_id != user.id:
        raise PermissionDenied("You can only view your own sales figures.")
    if show_sales and not show_all:
        salesperson_id = user.id                       # Sales staff: own figures only
    depts = list(session.scalars(select(Department).order_by(Department.code)))
    dept_name = {d.id: d.name for d in depts}
    scope = []
    if department_id:
        scope.append(dept_name.get(department_id, "?"))
    if salesperson_id:
        sp = session.get(User, salesperson_id)
        scope.append("My sales" if salesperson_id == user.id and not show_all
                     else (sp.full_name if sp else "?"))
    out = MeetingData(p, " / ".join(scope) or "All departments, all salespeople", show_sales,
                      show_all, user.can(Perm.VIEW_COSTS), settings.currency_code,
                      departments=[d.name for d in depts] + ["Unassigned"])
    out.colour_order = list(out.departments)

    def scoped(q):
        if department_id:
            q = q.where(Invoice.department_id == department_id)
        if salesperson_id:
            q = q.where(Invoice.salesperson_id == salesperson_id)
        return q

    if show_sales:
        trend_start = _month_start(p.end, 11)
        first = min(trend_start, p.prev_start)
        rows = session.execute(scoped(
            select(InvoiceLine, Invoice)
            .join(InvoiceLine.invoice)
            .options(joinedload(Invoice.customer), joinedload(Invoice.salesperson))
            .where(Invoice.issue_date >= first, Invoice.issue_date <= p.end))).all()
        out.months = [_month_start(p.end, 11 - i).strftime("%b %Y") for i in range(12)]
        month_idx = {_month_start(p.end, 11 - i): i for i in range(12)}
        monthly = {name: [Z] * 12 for name in out.departments}
        m_cost, m_net = [Z] * 12, [Z] * 12
        m_inv: list[set] = [set() for _ in range(12)]
        cur_m, prev_m = _month_start(p.end), _month_start(p.end, 1)
        daily, daily_prev = [Z] * p.end.day, [Z] * (_month_end(prev_m).day)
        by_sp: dict[str, Decimal] = defaultdict(lambda: Z)
        by_prod: dict[str, Decimal] = defaultdict(lambda: Z)
        by_cust: dict[str, Decimal] = defaultdict(lambda: Z)
        invoices = set()
        cost = Z
        for line, inv in rows:
            d = inv.issue_date
            if trend_start <= d <= p.end:
                mi = month_idx[_month_start(d)]
                monthly[dept_name.get(inv.department_id, "Unassigned")][mi] += line.net_amount
                m_net[mi] += line.net_amount
                m_cost[mi] += (line.unit_cost or Z) * line.quantity
                m_inv[mi].add(inv.id)
                if d >= cur_m:
                    daily[d.day - 1] += line.net_amount
                elif d >= prev_m:
                    daily_prev[d.day - 1] += line.net_amount
            if p.prev_start <= d <= p.prev_end:
                out.prev_net_sales += line.net_amount
            if p.start <= d <= p.end:
                out.net_sales += line.net_amount
                cost += (line.unit_cost or Z) * line.quantity
                invoices.add(inv.id)
                by_sp[inv.salesperson.full_name if inv.salesperson else "Unassigned"] += line.net_amount
                by_prod[line.description.split(" (")[0]] += line.net_amount
                by_cust[inv.bill_to_name] += line.net_amount
        out.monthly = {k: v for k, v in monthly.items() if any(v)}
        out.monthly_invoices = [len(x) for x in m_inv]
        if out.show_costs:
            out.monthly_margin = [n - c for n, c in zip(m_net, m_cost)]
        out.month_open = p.end < _month_end(p.end)
        out.mtd_label, out.mtd_prev_label = f"{cur_m:%B}", f"{prev_m:%B}"
        run = Z
        for v in daily:
            run += v
            out.mtd.append(run)
        run = Z
        for v in daily_prev:
            run += v
            out.mtd_prev.append(run)
        out.departments = list(out.monthly)
        out.invoice_count = len(invoices)
        if out.show_costs:
            out.gross_margin = out.net_sales - cost
        if show_all and not salesperson_id:
            out.by_salesperson = _top(by_sp, 12)
        out.top_products = _top(by_prod, 10)
        out.top_customers = _top(by_cust, 10)

        # receivables in scope
        t = today()
        buckets = {"Not due": Z, "1-30 days": Z, "31-60 days": Z, "61-90 days": Z, "90+ days": Z}
        for inv in session.scalars(scoped(select(Invoice).where(Invoice.total > Invoice.amount_paid))):
            late = (t - inv.due_date).days
            key = ("Not due" if late <= 0 else "1-30 days" if late <= 30 else "31-60 days"
                   if late <= 60 else "61-90 days" if late <= 90 else "90+ days")
            buckets[key] += inv.balance
            out.outstanding += inv.balance
            if late > 0:
                out.overdue += inv.balance
                out.overdue_count += 1
        out.ageing = list(buckets.items())

    if user.can(Perm.VIEW_STOCK):
        warn_until = today() + dt.timedelta(days=settings.expiry_warning_days)
        by_wh: dict[str, Decimal] = {w.label: Z for w in session.scalars(
            select(Warehouse).where(Warehouse.active.is_(True))
            .order_by(Warehouse.is_official.desc(), Warehouse.code))}
        for lvl in session.scalars(select(StockLevel).join(StockLevel.batch)
                                   .options(joinedload(StockLevel.batch).joinedload(Batch.product),
                                            joinedload(StockLevel.warehouse))
                                   .where(StockLevel.quantity > 0)):
            unit_cost = lvl.batch.unit_cost or lvl.batch.product.cost_price or Z
            amount = (unit_cost * lvl.quantity) if out.show_costs else Decimal(lvl.quantity)
            by_wh[lvl.warehouse.label] = by_wh.get(lvl.warehouse.label, Z) + amount
            out.stock_total += amount
            if lvl.batch.expiry_date <= warn_until:
                out.expiring_batches += 1
                out.expiring_value += amount
                b = lvl.batch
                out.expiring.append(ExpiringBatch(
                    f"{b.product.name} {b.product.strength}".strip(), b.batch_no, lvl.warehouse_id,
                    lvl.warehouse.code, lvl.quantity, (b.expiry_date - today()).days,
                    amount if out.show_costs else None))
        out.stock_by_warehouse = list(by_wh.items())
        out.expiring.sort(key=lambda e: (e.days_left, e.product))
    return out

