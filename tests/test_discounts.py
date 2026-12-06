"""Line discounts, whole-order / whole-invoice discounts and the Sales staff limit."""
from __future__ import annotations

from decimal import Decimal

import pytest

from ecl_inventory import db
from ecl_inventory.invoice_pdf import invoice_pdf_bytes
from ecl_inventory.models import Invoice
from ecl_inventory.services import catalog, explore, invoicing, sales
from ecl_inventory.services.common import ValidationError, get_settings
from ecl_inventory.services.sales import SOLineInput

from .conftest import stock
from .test_sales_tracking import run


def _quick(w, user, lines, **kw):
    with db.session_scope() as s:
        return invoicing.quick_invoice(s, w[user], department_id=w["euc"], customer_id=w["cust"],
                                       warehouse_id=w["ygn"], lines=lines, **kw).id


def test_percentage_extra_discount_shared_across_lines(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 300, 50)
    stock(w["vitc"], w["ygn"], "V1", 300, 50)
    # 10 x 1000 (5% line discount) + 5 x 2000 (5% tax), then 10% off the whole invoice
    inv_id = _quick(w, "manager", [SOLineInput(w["pcm"], 10, 5), SOLineInput(w["vitc"], 5)],
                    extra_discount_type="pct", extra_discount_value=10,
                    discount_reason="Prompt / cash payment")
    with db.session_scope() as s:
        inv = s.get(Invoice, inv_id)
        assert inv.subtotal == Decimal(20000)
        assert inv.extra_discount == Decimal(1950)                 # 10% of 19,500
        assert inv.discount_total == Decimal(500 + 1950)
        nets = [l.net_amount for l in inv.lines]
        assert nets == [Decimal(8550), Decimal(9000)]
        assert sum(l.extra_discount for l in inv.lines) == inv.extra_discount
        assert inv.tax_total == Decimal(450)                       # 5% of the discounted 9,000
        assert inv.total == Decimal(8550 + 9000 + 450)
        assert inv.discount_reason == "Prompt / cash payment"
        assert invoice_pdf_bytes(inv, get_settings(s)).startswith(b"%PDF")
    # analytics count sales after every discount
    assert run(explore.breakdown, w["manager"], "product", "this_month").total.net == Decimal(17550)


def test_fixed_amount_discount_and_free_goods(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 300, 50)
    inv_id = _quick(w, "manager", [SOLineInput(w["pcm"], 10)],
                    extra_discount_type="amount", extra_discount_value=333)
    with db.session_scope() as s:
        inv = s.get(Invoice, inv_id)
        assert inv.total == Decimal(10000 - 333) and inv.extra_discount == Decimal(333)
    # A 100% line discount gives goods free of charge (bonus stock)
    inv2 = _quick(w, "manager", [SOLineInput(w["pcm"], 2, 100)])
    with db.session_scope() as s:
        assert s.get(Invoice, inv2).total == 0
    with pytest.raises(ValidationError):
        _quick(w, "manager", [SOLineInput(w["pcm"], 1)], extra_discount_type="amount",
               extra_discount_value=5000)                          # more than the order is worth


def test_sales_staff_discount_limit(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 300, 50)
    with db.session_scope() as s:
        catalog.save_settings(s, w["admin"], {"max_sales_discount_pct": 10})
    with pytest.raises(ValidationError, match="up to 10%"):
        _quick(w, "sales", [SOLineInput(w["pcm"], 10, 5)], extra_discount_type="pct",
               extra_discount_value=6)
    assert _quick(w, "sales", [SOLineInput(w["pcm"], 10, 5)], extra_discount_type="pct",
                  extra_discount_value=5)
    assert _quick(w, "manager", [SOLineInput(w["pcm"], 1, 50)])      # managers have no limit


def test_discount_agreed_when_invoicing_an_order(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 300, 50)
    with db.session_scope() as s:
        o = sales.save_order(s, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
                             lines=[SOLineInput(w["pcm"], 4)], department_id=w["euc"])
        oid = o.id
        assert sales.order_totals(o, 0).total == Decimal(4000)
    for fn, who in [(sales.approve_order, "manager"), (sales.mark_picked, "warehouse"),
                    (sales.dispatch, "warehouse")]:
        run(fn, w[who], oid)
    with db.session_scope() as s:
        inv = invoicing.create_invoice(s, w["sales"], oid, extra_discount_type="amount",
                                       extra_discount_value=400, discount_reason="Loyal customer")
        assert inv.total == Decimal(3600) and inv.discount_reason == "Loyal customer"
        assert inv.order.extra_discount_value == Decimal(400)
