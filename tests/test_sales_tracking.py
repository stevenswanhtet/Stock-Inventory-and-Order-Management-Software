"""Departments, salesperson tracking, quick invoices and the meeting dashboard figures."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from ecl_inventory import db
from ecl_inventory.invoice_pdf import invoice_pdf_bytes
from ecl_inventory.models import Invoice, StockLevel
from ecl_inventory.security import Role
from ecl_inventory.services import analytics, catalog, explore, invoicing, reports, sales, users
from ecl_inventory.services.common import (InsufficientStock, PermissionDenied, ValidationError,
                                           get_settings)
from ecl_inventory.services.sales import SOLineInput, SOStatus

from .conftest import stock


def run(fn, *args, **kw):
    with db.session_scope() as s:
        return fn(s, *args, **kw)


def quick(w, user, qty=3, dept=None, **kw):
    with db.session_scope() as s:
        inv = invoicing.quick_invoice(s, w[user], department_id=dept or w["euc"], customer_id=w["cust"],
                                      warehouse_id=w["ygn"], lines=[SOLineInput(w["pcm"], qty)], **kw)
        return inv.id


def test_quick_invoice_deducts_stock_fefo(world):
    w = world
    stock(w["pcm"], w["ygn"], "OLD", 60, 2)
    stock(w["pcm"], w["ygn"], "NEW", 400, 10)
    inv_id = quick(w, "sales", qty=5, bill_to_name="City Pharmacy (Head Office)")
    with db.session_scope() as s:
        inv = s.get(Invoice, inv_id)
        assert inv.order.status == SOStatus.INVOICED
        assert inv.salesperson_id == w["sales"].id
        assert inv.department_id == w["euc"]
        assert inv.bill_to_name == "City Pharmacy (Head Office)"
        assert [(l.batch_no, l.quantity) for l in inv.lines] == [("OLD", 2), ("NEW", 3)]
        assert inv.total == Decimal("5000")
        assert all(l.unit_cost == Decimal("600") for l in inv.lines)   # product cost fallback
        left = {lvl.batch.batch_no: (lvl.quantity, lvl.reserved) for lvl in s.query(StockLevel)}
        assert left == {"OLD": (0, 0), "NEW": (7, 0)}
        pdf = invoice_pdf_bytes(inv, get_settings(s))
        assert pdf.startswith(b"%PDF")


def test_quick_invoice_is_all_or_nothing(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 100, 2)
    with pytest.raises(InsufficientStock):
        quick(w, "sales", qty=5)
    with db.session_scope() as s:
        assert s.query(Invoice).count() == 0
        assert sales.list_orders(s, w["admin"]) == []
        assert s.query(StockLevel).one().quantity == 2


def test_quick_invoice_permissions_and_dates(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 100, 20)
    with pytest.raises(PermissionDenied):
        quick(w, "warehouse")
    with pytest.raises(ValidationError):
        quick(w, "sales", issue_date=dt.date.today() + dt.timedelta(days=1))


def test_department_required_when_several(world):
    w = world
    run(catalog.save_department, w["admin"], {"code": "RICO", "name": "Ri and Co"})
    stock(w["pcm"], w["ygn"], "P1", 100, 20)
    with pytest.raises(ValidationError, match="department"):
        run(sales.save_order, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
            lines=[SOLineInput(w["pcm"], 1)])
    with pytest.raises(PermissionDenied):
        run(catalog.save_department, w["sales"], {"code": "X", "name": "X"})


def test_sales_staff_credit_only_themselves(world):
    w = world
    with db.session_scope() as s:
        other = users.to_current(users.create_user(
            s, w["admin"], username="sales2", full_name="Second Seller", role=Role.SALES,
            password="Passw0rd1", must_change_password=False))
    w["sales2"] = other
    stock(w["pcm"], w["ygn"], "P1", 100, 50)
    with pytest.raises(ValidationError, match="own name"):
        quick(w, "sales", salesperson_id=other.id)
    # a manager may record a sale for a salesperson
    inv_id = quick(w, "manager", salesperson_id=other.id)
    with db.session_scope() as s:
        assert s.get(Invoice, inv_id).salesperson_id == other.id
    # the warehouse user cannot be credited with sales
    with pytest.raises(ValidationError):
        quick(w, "manager", salesperson_id=w["warehouse"].id)


def test_sales_figures_own_only_for_sales_staff(world):
    w = world
    with db.session_scope() as s:
        other = users.to_current(users.create_user(
            s, w["admin"], username="sales2", full_name="Second Seller", role=Role.SALES,
            password="Passw0rd1", must_change_password=False))
    w["sales2"] = other
    stock(w["pcm"], w["ygn"], "P1", 300, 100)
    quick(w, "sales", qty=3)
    quick(w, "sales2", qty=7)
    t = dt.date.today()
    start = t.replace(day=1)

    mine = run(reports.sales_by, w["sales"], start, t, "salesperson")
    assert [(r.name, r.quantity) for r in mine] == [("Sales / Order staff", 3)]
    # asking for someone else's figures is silently limited to your own
    assert run(reports.sales_by, w["sales"], start, t, "product", salesperson_id=other.id)[0].quantity == 3
    everyone = run(reports.sales_by, w["manager"], start, t, "salesperson")
    assert sorted((r.name, r.quantity) for r in everyone) == [("Sales / Order staff", 3), ("Second Seller", 7)]
    with pytest.raises(PermissionDenied):
        run(reports.sales_by, w["warehouse"], start, t)

    d = run(analytics.meeting_data, w["sales"], "this_month")
    assert d.net_sales == Decimal("3000") and d.scope_label == "My sales"
    with pytest.raises(PermissionDenied):
        run(analytics.meeting_data, w["sales"], "this_month", salesperson_id=other.id)
    m = run(analytics.meeting_data, w["manager"], "this_month")
    assert m.net_sales == Decimal("10000") and m.invoice_count == 2
    assert m.gross_margin == Decimal("4000")           # (1000 - 600) x 10
    assert {r.name: r.net for r in run(explore.breakdown, w["manager"], "salesperson", "this_month").rows} \
        == {"Second Seller": Decimal("7000"), "Sales / Order staff": Decimal("3000")}
    assert m.monthly["Eucalyptus"][-1] == Decimal("10000")
    assert m.outstanding == Decimal("10000") and m.overdue == 0
    assert m.stock_total == Decimal(90 * 600)
    wh = run(analytics.meeting_data, w["warehouse"], "this_month")
    assert not wh.show_sales and wh.net_sales == 0 and wh.stock_total == 90   # units, no costs


def test_periods():
    on = dt.date(2026, 5, 15)
    p = analytics.period("last_month", on)
    assert (p.start, p.end, p.prev_start, p.prev_end) == (
        dt.date(2026, 4, 1), dt.date(2026, 4, 30), dt.date(2026, 3, 1), dt.date(2026, 3, 31))
    q = analytics.period("last_quarter", on)
    assert (q.start, q.end) == (dt.date(2026, 1, 1), dt.date(2026, 3, 31))
    assert analytics.period("this_quarter", on).start == dt.date(2026, 4, 1)
    y = analytics.period("last_12", on)
    assert (y.start, y.end) == (dt.date(2025, 6, 1), on)
    jan = analytics.period("last_month", dt.date(2026, 1, 10))
    assert (jan.start, jan.end) == (dt.date(2025, 12, 1), dt.date(2025, 12, 31))
