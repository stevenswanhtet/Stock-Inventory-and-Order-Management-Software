import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import select

from ecl_inventory import db
from ecl_inventory.invoice_pdf import invoice_pdf_bytes
from ecl_inventory.models import Invoice, StockLevel, StockMovement
from ecl_inventory.numwords import amount_in_words
from ecl_inventory.services import inventory, invoicing, purchasing, reports, sales, users
from ecl_inventory.services.common import (InsufficientStock, PermissionDenied, ValidationError,
                                           get_settings)
from ecl_inventory.services.sales import SOLineInput, SOStatus

from .conftest import stock


def levels():
    with db.session_scope() as s:
        return {(l.batch.batch_no, l.warehouse.code): (l.quantity, l.reserved)
                for l in s.scalars(select(StockLevel))}


def make_order(w, user, lines, wh="ygn"):
    with db.session_scope() as s:
        return sales.save_order(s, w[user], customer_id=w["cust"], warehouse_id=w[wh],
                                lines=[SOLineInput(*l) for l in lines]).id


def run(fn, *args, **kw):
    with db.session_scope() as s:
        return fn(s, *args, **kw)


# --- FEFO allocation ---------------------------------------------------------

def test_fefo_allocates_earliest_expiry_first_and_skips_expired(world):
    w = world
    stock(w["pcm"], w["ygn"], "LATE", 400, 50)
    stock(w["pcm"], w["ygn"], "EARLY", 60, 30)
    # A batch that expires tomorrow is still on the shelf; a minimum shelf life excludes it.
    stock(w["pcm"], w["ygn"], "NEARLY", 1, 100)
    with db.session_scope() as s:
        get_settings(s).min_shelf_life_days = 30
    oid = make_order(w, "sales", [(w["pcm"], 40)])
    run(sales.approve_order, w["manager"], oid)
    lv = levels()
    assert lv[("EARLY", "YGN")] == (30, 30)
    assert lv[("LATE", "YGN")] == (50, 10)
    assert lv[("NEARLY", "YGN")] == (100, 0)


def test_cannot_overcommit_stock(world):
    w = world
    stock(w["pcm"], w["ygn"], "B1", 100, 10)
    o1 = make_order(w, "sales", [(w["pcm"], 8)])
    o2 = make_order(w, "sales", [(w["pcm"], 5)])
    run(sales.approve_order, w["manager"], o1)
    with pytest.raises(InsufficientStock):
        run(sales.approve_order, w["manager"], o2)
    # failed approval leaves no partial reservation behind
    assert levels()[("B1", "YGN")] == (10, 8)
    with db.session_scope() as s:
        assert s.get(sales.SalesOrder, o2).status == SOStatus.DRAFT


def test_stock_in_other_warehouse_is_not_used(world):
    w = world
    stock(w["pcm"], w["mdy"], "B1", 100, 50)
    oid = make_order(w, "sales", [(w["pcm"], 5)], wh="ygn")
    with pytest.raises(InsufficientStock):
        run(sales.approve_order, w["manager"], oid)


# --- Full order workflow -------------------------------------------------------

def test_full_order_to_invoice_and_payment(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 30, 6)
    stock(w["pcm"], w["ygn"], "P2", 300, 100)
    stock(w["vitc"], w["ygn"], "V1", 300, 100)
    oid = make_order(w, "sales", [(w["pcm"], 10, 10), (w["vitc"], 3)])  # 10% discount on PCM

    for fn, who in [(sales.approve_order, "manager"), (sales.mark_picked, "warehouse"),
                    (sales.dispatch, "warehouse")]:
        run(fn, w[who], oid)
    lv = levels()
    assert lv[("P1", "YGN")] == (0, 0) and lv[("P2", "YGN")] == (96, 0)
    assert lv[("V1", "YGN")] == (97, 0)

    with db.session_scope() as s:
        inv = invoicing.create_invoice(s, w["sales"], oid)
        # one invoice line per batch shipped: P1 x6, P2 x4, V1 x3
        assert [(l.batch_no, l.quantity) for l in inv.lines] == [("P1", 6), ("P2", 4), ("V1", 3)]
        assert inv.subtotal == Decimal("16000")           # 10*1000 + 3*2000
        assert inv.discount_total == Decimal("1000")     # 10% of 10,000
        assert inv.tax_total == Decimal("300")           # 5% of 6,000
        assert inv.total == Decimal("15300")
        assert inv.due_date == inv.issue_date + dt.timedelta(days=30)
        assert inv.number.startswith("INV-")
        inv_id = inv.id
        pdf = invoice_pdf_bytes(inv, get_settings(s))
        assert pdf.startswith(b"%PDF") and len(pdf) > 3000
        assert s.get(sales.SalesOrder, oid).status == SOStatus.INVOICED

    with pytest.raises(ValidationError):
        run(invoicing.create_invoice, w["sales"], oid)          # cannot invoice twice
    with pytest.raises(ValidationError):
        run(invoicing.record_payment, w["sales"], inv_id, amount=20000)   # overpayment
    run(invoicing.record_payment, w["sales"], inv_id, amount=5300)
    with db.session_scope() as s:
        assert s.get(Invoice, inv_id).status_on(dt.date.today()) == "PARTIALLY PAID"
        assert s.get(Invoice, inv_id).status_on(dt.date.today() + dt.timedelta(days=31)) == "OVERDUE"
    run(invoicing.record_payment, w["sales"], inv_id, amount=10000)
    with db.session_scope() as s:
        assert s.get(Invoice, inv_id).status_on(dt.date.today()) == "PAID"

    # every quantity change is in the ledger
    with db.session_scope() as s:
        dispatched = [m.quantity for m in s.scalars(select(StockMovement)
                                                    .where(StockMovement.movement_type == "DISPATCH"))]
        assert sorted(dispatched) == [-6, -4, -3]


def test_workflow_steps_must_be_in_order(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 100, 10)
    oid = make_order(w, "sales", [(w["pcm"], 2)])
    with pytest.raises(ValidationError):
        run(sales.dispatch, w["warehouse"], oid)
    with pytest.raises(ValidationError):
        run(invoicing.create_invoice, w["sales"], oid)
    run(sales.approve_order, w["manager"], oid)
    with pytest.raises(ValidationError):
        run(sales.save_order, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
            lines=[SOLineInput(w["pcm"], 1)], order_id=oid)   # approved orders are locked


def test_cancel_releases_reservation(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 100, 10)
    oid = make_order(w, "sales", [(w["pcm"], 7)])
    run(sales.approve_order, w["manager"], oid)
    run(sales.mark_picked, w["warehouse"], oid)
    with pytest.raises(PermissionDenied):
        run(sales.cancel_order, w["sales"], oid)       # only managers cancel approved orders
    run(sales.cancel_order, w["manager"], oid)
    assert levels()[("P1", "YGN")] == (10, 0)


# --- Permissions ------------------------------------------------------------------

@pytest.mark.parametrize("who,fn,args", [
    ("warehouse", "create_order", ()),
    ("sales", "approve", ()),
    ("sales", "adjust", ()),
    ("warehouse", "invoice_list", ()),
    ("sales", "create_po", ()),
    ("manager", "create_user", ()),
])
def test_role_restrictions(world, who, fn, args):
    w = world
    lvl = stock(w["pcm"], w["ygn"], "P1", 100, 10)
    oid = make_order(w, "sales", [(w["pcm"], 1)])
    calls = {
        "create_order": lambda s: sales.save_order(s, w[who], customer_id=w["cust"],
                                                   warehouse_id=w["ygn"], lines=[SOLineInput(w["pcm"], 1)]),
        "approve": lambda s: sales.approve_order(s, w[who], oid),
        "adjust": lambda s: inventory.adjust_stock(s, w[who], lvl, -1, "Damaged"),
        "invoice_list": lambda s: invoicing.list_invoices(s, w[who]),
        "create_po": lambda s: purchasing.save_purchase_order(
            s, w[who], supplier_id=w["sup"], warehouse_id=w["ygn"],
            lines=[purchasing.POLineInput(w["pcm"], 5, 100)]),
        "create_user": lambda s: users.create_user(s, w[who], username="x1", full_name="X",
                                                   role="sales", password="Passw0rd1"),
    }
    with pytest.raises(PermissionDenied):
        run(calls[fn])


def test_sales_cannot_override_price_but_manager_can(world):
    w = world
    with db.session_scope() as s:
        o = sales.save_order(s, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
                             lines=[SOLineInput(w["pcm"], 1, 0, "1")])
        assert o.lines[0].unit_price == Decimal("1000")
        o = sales.save_order(s, w["manager"], customer_id=w["cust"], warehouse_id=w["ygn"],
                             lines=[SOLineInput(w["pcm"], 1, 0, "800")])
        assert o.lines[0].unit_price == Decimal("800")


# --- Purchasing -------------------------------------------------------------------

def test_purchase_order_receiving(world):
    w = world
    with db.session_scope() as s:
        po = purchasing.save_purchase_order(s, w["manager"], supplier_id=w["sup"], warehouse_id=w["ygn"],
                                            lines=[purchasing.POLineInput(w["pcm"], 100, 550)])
        po_id, line_id = po.id, po.lines[0].id
    with pytest.raises(ValidationError):   # not approved yet
        run(purchasing.receive_purchase_order, w["warehouse"], po_id,
            [purchasing.ReceiptInput(line_id, 10, "A", dt.date.today() + dt.timedelta(days=300))])
    run(purchasing.approve_purchase_order, w["manager"], po_id)
    exp = dt.date.today() + dt.timedelta(days=300)
    run(purchasing.receive_purchase_order, w["warehouse"], po_id,
        [purchasing.ReceiptInput(line_id, 60, "a1", exp), purchasing.ReceiptInput(line_id, 10, "A2", exp)])
    with db.session_scope() as s:
        assert s.get(purchasing.PurchaseOrder, po_id).status == purchasing.POStatus.PARTIAL
    with pytest.raises(ValidationError):   # over-receipt
        run(purchasing.receive_purchase_order, w["warehouse"], po_id,
            [purchasing.ReceiptInput(line_id, 31, "A3", exp)])
    with pytest.raises(ValidationError):   # same batch, different expiry
        run(purchasing.receive_purchase_order, w["warehouse"], po_id,
            [purchasing.ReceiptInput(line_id, 5, "A1", exp + dt.timedelta(days=1))])
    with pytest.raises(ValidationError):   # already expired
        run(purchasing.receive_purchase_order, w["warehouse"], po_id,
            [purchasing.ReceiptInput(line_id, 5, "OLD", dt.date.today())])
    run(purchasing.receive_purchase_order, w["warehouse"], po_id,
        [purchasing.ReceiptInput(line_id, 30, "A1", exp)])
    with db.session_scope() as s:
        assert s.get(purchasing.PurchaseOrder, po_id).status == purchasing.POStatus.RECEIVED
    lv = levels()
    assert lv[("A1", "YGN")] == (90, 0) and lv[("A2", "YGN")] == (10, 0)


def test_transfer_and_adjust(world):
    w = world
    lvl = stock(w["pcm"], w["ygn"], "P1", 100, 20)
    run(inventory.transfer_stock, w["warehouse"], lvl, w["mdy"], 5)
    run(inventory.adjust_stock, w["warehouse"], lvl, -3, "Damaged")
    lv = levels()
    assert lv[("P1", "YGN")] == (12, 0) and lv[("P1", "MDY")] == (5, 0)
    with pytest.raises(InsufficientStock):
        run(inventory.transfer_stock, w["warehouse"], lvl, w["mdy"], 13)
    with pytest.raises(ValidationError):
        run(inventory.adjust_stock, w["warehouse"], lvl, -1, "  ")   # reason required


def test_reserved_stock_cannot_be_adjusted_away(world):
    w = world
    lvl = stock(w["pcm"], w["ygn"], "P1", 100, 10)
    oid = make_order(w, "sales", [(w["pcm"], 8)])
    run(sales.approve_order, w["manager"], oid)
    with pytest.raises(InsufficientStock):
        run(inventory.adjust_stock, w["warehouse"], lvl, -3, "Damaged")


# --- Users ----------------------------------------------------------------------------

def test_password_rules_and_login(world):
    w = world
    with pytest.raises(ValidationError):
        run(users.create_user, w["admin"], username="bob", full_name="Bob", role="sales", password="short1")
    with pytest.raises(ValidationError):
        run(users.create_user, w["admin"], username="bob", full_name="Bob", role="sales", password="lettersonly")
    run(users.create_user, w["admin"], username="bob", full_name="Bob", role="sales", password="Passw0rd1")
    assert run(users.authenticate, "BOB", "Passw0rd1").username == "bob"
    with pytest.raises(users.AuthenticationError):
        run(users.authenticate, "bob", "wrong-password1")


def test_last_admin_cannot_be_removed(world):
    w = world
    with pytest.raises(ValidationError):
        run(users.update_user, w["admin"], w["admin"].id, full_name="A", email="", role="manager",
            active=True)


def test_disabled_user_cannot_log_in(world):
    w = world
    run(users.update_user, w["admin"], w["sales"].id, full_name="S", email="", role="sales", active=False)
    with pytest.raises(users.AuthenticationError):
        run(users.authenticate, "sales", "Passw0rd1")


# --- Misc -------------------------------------------------------------------------------

def test_document_numbers_are_sequential(world):
    w = world
    nums = []
    for _ in range(3):
        with db.session_scope() as s:
            nums.append(sales.save_order(s, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
                                         lines=[SOLineInput(w["pcm"], 1)]).number)
    y = dt.date.today().year
    assert nums == [f"SO-{y}-00001", f"SO-{y}-00002", f"SO-{y}-00003"]


def test_amount_in_words():
    assert amount_in_words(Decimal("1165000"), "MMK") == \
        "Myanmar Kyats One Million One Hundred Sixty-Five Thousand Only"
    assert amount_in_words(Decimal("12.50"), "USD", 2) == "US Dollars Twelve and Fifty Cents Only"
    assert amount_in_words(Decimal("0"), "MMK") == "Myanmar Kyats Zero Only"


def test_dashboard_and_reports(world):
    w = world
    stock(w["pcm"], w["ygn"], "P1", 30, 5)    # below reorder level 10, expiring soon
    d = run(reports.dashboard, w["manager"])
    assert d.low_stock == 1 and d.expiring_soon == 1
    whs, rows = run(reports.stock_summary, w["manager"])
    assert "YGN" in whs and next(r for r in rows if r.sku == "PCM").on_hand == 5
    with pytest.raises(PermissionDenied):
        run(reports.aged_receivables, w["warehouse"])


def test_single_official_warehouse(world):
    from ecl_inventory.models import Warehouse
    from ecl_inventory.services import catalog
    w = world
    with db.session_scope() as s:
        # the first warehouse created (YGN) became official automatically
        assert [x.code for x in s.query(Warehouse).filter_by(is_official=True)] == ["YGN"]
        assert catalog.list_warehouses(s)[0].code == "YGN"
    run(catalog.save_warehouse, w["admin"], {"code": "MDY", "name": "Mandalay", "is_official": True},
        w["mdy"])
    with db.session_scope() as s:
        assert [x.code for x in s.scalars(select(Warehouse).where(Warehouse.is_official))] == ["MDY"]
        assert catalog.list_warehouses(s)[0].code == "MDY"
    with pytest.raises(ValidationError):   # cannot leave the company without an official warehouse
        run(catalog.save_warehouse, w["admin"], {"code": "MDY", "name": "Mandalay", "is_official": False},
            w["mdy"])
    with pytest.raises(ValidationError):   # official warehouse cannot be deactivated
        run(catalog.save_warehouse, w["admin"], {"code": "MDY", "name": "Mandalay", "active": False},
            w["mdy"])
    with pytest.raises(PermissionDenied):
        run(catalog.save_warehouse, w["sales"], {"code": "YGN", "name": "Yangon", "is_official": True},
            w["ygn"])
