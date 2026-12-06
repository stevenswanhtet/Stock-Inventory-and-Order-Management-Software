"""Drill-down figures for the EOS Dashboard app (per salesperson, product, customer,
department and warehouse)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from ecl_inventory import db, seed
from ecl_inventory.security import Role
from ecl_inventory.services import analytics, explore, users
from ecl_inventory.services.common import PermissionDenied

from .conftest import stock
from .test_sales_tracking import quick, run


@pytest.fixture()
def sold(world):
    w = world
    with db.session_scope() as s:
        w["sales2"] = users.to_current(users.create_user(
            s, w["admin"], username="sales2", full_name="Second Seller", role=Role.SALES,
            password="Passw0rd1", must_change_password=False))
    stock(w["pcm"], w["ygn"], "P1", 300, 100)
    stock(w["pcm"], w["mdy"], "M1", 20, 10)            # expires within the warning window
    w["inv1"] = quick(w, "sales", qty=3)
    w["inv2"] = quick(w, "sales2", qty=7)
    return w


def test_breakdown_per_dimension(sold):
    w = sold
    by_sp = run(explore.breakdown, w["manager"], "salesperson", "this_month")
    assert [(r.name, r.net, r.qty) for r in by_sp.rows] == [
        ("Second Seller", Decimal("7000"), 7), ("Sales / Order staff", Decimal("3000"), 3)]
    assert by_sp.total.net == Decimal("10000") and by_sp.rows[0].share == pytest.approx(70)
    assert by_sp.rows[0].margin == Decimal("2800")      # (1000 - 600) x 7
    assert by_sp.rows[0].outstanding == Decimal("7000") and not by_sp.rows[0].overdue
    prod = run(explore.breakdown, w["manager"], "product", "this_month")
    assert [(r.id, r.qty, r.invoice_count) for r in prod.rows] == [(w["pcm"], 10, 2)]
    assert prod.rows[0].outstanding is None             # money owed is per invoice, not product
    cust = run(explore.breakdown, w["manager"], "customer", "this_month")
    assert [(r.name, r.net) for r in cust.rows] == [("City Pharmacy", Decimal("10000"))]
    dept = run(explore.breakdown, w["manager"], "department", "this_month")
    assert [(r.id, r.net) for r in dept.rows] == [(w["euc"], Decimal("10000"))]
    # filters narrow every breakdown, and the totals agree with the overview
    only = run(explore.breakdown, w["manager"], "product", "this_month", salesperson_id=w["sales2"].id)
    assert only.total.net == Decimal("7000")
    assert run(analytics.meeting_data, w["manager"], "this_month").net_sales == by_sp.total.net


def test_detail_and_drill_through(sold):
    w = sold
    d = run(explore.detail, w["manager"], "product", w["pcm"], "this_month")
    assert d.name == "Paracetamol 500 mg" and d.info.startswith("PCM")
    assert d.row.net == Decimal("10000") and d.trend[-1] == Decimal("10000") and d.trend_qty[-1] == 10
    assert {n for _k, n, _v in d.splits["salesperson"]} == {"Second Seller", "Sales / Order staff"}
    assert [i.id for i in d.invoices] == [w["inv2"], w["inv1"]]            # newest first
    assert sorted((s.warehouse.split(" ")[0], s.qty) for s in d.stock) == [("MDY", 10), ("YGN", 90)]
    sp = run(explore.detail, w["manager"], "salesperson", w["sales2"].id, "this_month")
    assert sp.row.net == Decimal("7000") and sp.row.outstanding == Decimal("7000")
    assert dict((n, v) for n, v in sp.ageing)["Not due"] == Decimal("7000")
    assert [k for k, _n, _v in sp.splits["product"]] == [w["pcm"]]
    inv, lines, salesperson = run(explore.invoice_lines, w["manager"], w["inv2"])
    assert inv.total == Decimal("7000") and lines[0].quantity == 7 and salesperson == "Second Seller"


def test_sales_staff_see_only_their_own(sold):
    w = sold
    mine = run(explore.breakdown, w["sales"], "customer", "this_month")
    assert mine.total.net == Decimal("3000")
    with pytest.raises(PermissionDenied):
        run(explore.breakdown, w["sales"], "product", "this_month", salesperson_id=w["sales2"].id)
    with pytest.raises(PermissionDenied):
        run(explore.invoice_lines, w["sales"], w["inv2"])
    with pytest.raises(PermissionDenied):
        run(explore.breakdown, w["warehouse"], "product", "this_month")
    assert run(explore.detail, w["sales"], "product", w["pcm"], "this_month").row.net == Decimal("3000")


def test_unassigned_and_custom_period(sold):
    w = sold
    t = dt.date.today()
    p = analytics.make_period("custom", t, t - dt.timedelta(days=9))       # reversed dates are fine
    assert (p.start, p.end) == (t - dt.timedelta(days=9), t)
    assert (p.prev_end, p.prev_start) == (p.start - dt.timedelta(days=1), p.start - dt.timedelta(days=10))
    b = run(explore.breakdown, w["manager"], "department", "custom", t - dt.timedelta(days=9), t)
    assert b.total.net == Decimal("10000")
    none = run(explore.detail, w["manager"], "salesperson", None, "this_month")
    assert none.name == explore.UNASSIGNED and none.row.net == 0
    assert explore.from_row_key(explore.row_key(None)) is None


def test_warehouses(sold):
    w = sold
    rows, costs, _cur, days = run(explore.warehouses, w["manager"])
    by = {r.id: r for r in rows}
    assert costs and by[w["ygn"]].units == 90 and by[w["ygn"]].value == Decimal(90 * 600)
    assert by[w["mdy"]].expiring_batches == 1 and by[w["ygn"]].expiring_batches == 0
    wd = run(explore.warehouse_detail, w["manager"], w["mdy"])
    assert [(p.product_id, p.units) for p in wd.products] == [(w["pcm"], 10)]
    wrows, costs, _c, _d = run(explore.warehouses, w["warehouse"])
    assert not costs and all(r.value is None for r in wrows)


def test_training_data_breakdowns(engine):
    with db.session_scope() as s:
        seed.load_demo_data(s, seed.bootstrap(s, "admin", "Admin12345"))
    with db.session_scope() as s:
        mgr = users.to_current(users.authenticate(s, "manager", seed.DEMO_PASSWORD))
        totals = {dim: explore.breakdown(s, mgr, dim, "last_12").total.net for dim in explore.DIMS}
        assert len(set(totals.values())) == 1 and next(iter(totals.values())) > 0
        top = explore.breakdown(s, mgr, "department", "last_12").rows[0]
        d = explore.detail(s, mgr, "department", top.id, "last_12")
        assert d.row.net == top.net and sum(d.trend) >= d.row.net and d.invoices
