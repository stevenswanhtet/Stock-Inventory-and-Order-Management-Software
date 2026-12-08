"""Version 0.2: supplier returns, stock on hold, closing POs short, voided payments,
department visibility, sign-in lock, low stock on sellable stock."""
import datetime as dt
from decimal import Decimal

import pytest

from ecl_inventory import db
from ecl_inventory.models import Invoice, Payment, StockLevel, StockMovement, User
from ecl_inventory.security import Role
from ecl_inventory.services import (catalog, inventory, invoicing, purchasing, reports, sales,
                                    supplier_returns as sr_service, users)
from ecl_inventory.services.common import InsufficientStock, NotFound, ValidationError
from ecl_inventory.services.sales import SOLineInput
from ecl_inventory.services.supplier_returns import ReturnLineInput, SRStatus

from .conftest import stock

EXP = dt.date.today() + dt.timedelta(days=400)


def _received_po(w, qty=100, hold=0, receive=None):
    with db.session_scope() as s:
        po = purchasing.save_purchase_order(s, w["admin"], supplier_id=w["sup"], warehouse_id=w["ygn"],
                                            lines=[purchasing.POLineInput(w["pcm"], qty, 500)])
        purchasing.approve_purchase_order(s, w["admin"], po.id)
        purchasing.receive_purchase_order(s, w["warehouse"], po.id, [purchasing.ReceiptInput(
            po.lines[0].id, receive or qty, "B1", EXP, hold=hold)])
        return po.id


def _level(product_id, wh):
    with db.session_scope() as s:
        lvl = s.query(StockLevel).join(StockLevel.batch).filter(
            StockLevel.warehouse_id == wh).all()
        return [(l.id, l.quantity, l.reserved, l.held) for l in lvl if l.batch.product_id == product_id]


def test_damaged_on_arrival_is_held_and_never_sold(world):
    w = world
    _received_po(w, qty=10, hold=4)
    [(lid, qty, res, held)] = _level(w["pcm"], w["ygn"])
    assert (qty, held) == (10, 4)
    with db.session_scope() as s:
        assert inventory.available_to_sell(s, w["pcm"], w["ygn"]) == 6
        o = sales.save_order(s, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
                             lines=[SOLineInput(w["pcm"], 7)], department_id=w["euc"])
        with pytest.raises(Exception):
            sales.approve_order(s, w["manager"], o.id)
    with db.session_scope() as s:
        with pytest.raises(Exception):                      # held stock cannot be moved either
            inventory.transfer_stock(s, w["warehouse"], lid, w["mdy"], 7)
    with db.session_scope() as s:
        inventory.set_hold(s, w["warehouse"], lid, -4, "checked, boxes fine")
        assert inventory.available_to_sell(s, w["pcm"], w["ygn"]) == 10


def test_supplier_return_refund(world):
    w = world
    po_id = _received_po(w, qty=10, hold=3)
    with db.session_scope() as s:
        [r] = sr_service.returnable_stock(s, w["manager"], po_id)
        assert (r.held, r.free, r.returnable) == (3, 7, 10)
        ret = sr_service.create_return(s, w["manager"], po_id, [ReturnLineInput(r.stock_level_id, 3)],
                                       "Damaged on arrival")
        rid, number = ret.id, ret.number
        assert ret.total == Decimal(1500) and ret.status == SRStatus.AWAITING
    assert number.startswith("SR-")
    [(lid, qty, res, held)] = _level(w["pcm"], w["ygn"])
    assert (qty, held) == (7, 0)                            # held units went first
    with db.session_scope() as s:
        mv = s.query(StockMovement).filter(StockMovement.reference == number).one()
        assert mv.quantity == -3 and mv.movement_type == "SUPPLIER_RETURN"
        with pytest.raises(Exception):                      # warehouse staff cannot settle money
            sr_service.settle(s, w["warehouse"], rid, SRStatus.REFUNDED, 1500)
    with db.session_scope() as s:
        sr_service.settle(s, w["manager"], rid, SRStatus.REFUNDED, 1500, method="Bank transfer",
                          reference="TT-991")
    with db.session_scope() as s:
        with pytest.raises(ValidationError):                # settled once only
            sr_service.settle(s, w["manager"], rid, SRStatus.REFUNDED, 1500)
    with db.session_scope() as s:
        [row] = sr_service.summary(s, w["manager"])
        assert (row.returns, row.value, row.refunded, row.awaiting) == (1, 1500, 1500, 0)


def test_supplier_return_credit_and_replacement(world):
    w = world
    po_id = _received_po(w, qty=20)
    with db.session_scope() as s:
        [r] = sr_service.returnable_stock(s, w["manager"], po_id)
        a = sr_service.create_return(s, w["manager"], po_id, [ReturnLineInput(r.stock_level_id, 5)],
                                     "Wrong item / strength").id
        b = sr_service.create_return(s, w["manager"], po_id, [ReturnLineInput(r.stock_level_id, 2)],
                                     "Damaged on arrival").id
        with pytest.raises(ValidationError):                # cannot return more than is left
            sr_service.create_return(s, w["manager"], po_id,
                                     [ReturnLineInput(r.stock_level_id, 14)], "Other")
    with db.session_scope() as s:
        sr_service.settle(s, w["manager"], a, SRStatus.CREDITED, 2500)
        assert sr_service.summary(s, w["manager"])[0].credit_unused == 2500
        later = purchasing.save_purchase_order(s, w["admin"], supplier_id=w["sup"], warehouse_id=w["ygn"],
                                               lines=[purchasing.POLineInput(w["pcm"], 5, 500)]).number
        sr_service.use_credit(s, w["manager"], a, later)
        assert sr_service.summary(s, w["manager"])[0].credit_unused == 0
    with db.session_scope() as s:
        sr_service.receive_replacement(s, w["warehouse"], b, [(w["pcm"], "B2", EXP, 2)])
    [*levels] = _level(w["pcm"], w["ygn"])
    assert sum(q for _i, q, _r, _h in levels) == 20 - 5 - 2 + 2


def test_close_po_short(world):
    w = world
    po_id = _received_po(w, qty=100, receive=60)
    with db.session_scope() as s:
        with pytest.raises(ValidationError):
            purchasing.close_short(s, w["manager"], po_id, "  ")
        purchasing.close_short(s, w["manager"], po_id, "Supplier out of stock")
    with db.session_scope() as s:
        po = s.get(purchasing.PurchaseOrder, po_id)
        assert po.status == purchasing.POStatus.CLOSED and po.close_reason
        with pytest.raises(ValidationError):                # nothing more can be received
            purchasing.receive_purchase_order(s, w["warehouse"], po_id, [purchasing.ReceiptInput(
                po.lines[0].id, 10, "B9", EXP)])


def _invoice(w, who="sales", dept="euc"):
    stock(w["pcm"], w["ygn"], f"S{who}{dept}", 300, 50)
    with db.session_scope() as s:
        inv = invoicing.quick_invoice(s, w[who], department_id=w[dept], customer_id=w["cust"],
                                      warehouse_id=w["ygn"], lines=[SOLineInput(w["pcm"], 2)])
        return inv.id


def test_voided_payment_stays_on_record(world):
    w = world
    inv_id = _invoice(w)
    with db.session_scope() as s:
        p1 = invoicing.record_payment(s, w["sales"], inv_id, amount=500).id
        invoicing.record_payment(s, w["sales"], inv_id, amount=300)
    with db.session_scope() as s:
        invoicing.void_payment(s, w["manager"], p1, "entered twice")
    with db.session_scope() as s:
        inv = s.get(Invoice, inv_id)
        assert inv.amount_paid == 300 and len(inv.payments) == 2
        p = s.get(Payment, p1)
        assert p.voided and p.void_reason == "entered twice" and p.voided_by_id == w["manager"].id
        with pytest.raises(ValidationError):
            invoicing.void_payment(s, w["manager"], p1, "again")


def test_sales_staff_see_their_department(world):
    w = world
    with db.session_scope() as s:
        ri = catalog.save_department(s, w["admin"], {"code": "RICO", "name": "Ri and Co"}).id
        mk = lambda name, dept: users.to_current(users.create_user(   # noqa: E731
            s, w["admin"], username=name, full_name=name, role=Role.SALES, password="Passw0rd1",
            must_change_password=False, department_id=dept))
        euc_a, euc_b, rico = mk("euca", w["euc"]), mk("eucb", w["euc"]), mk("rico", ri)
    w.update(euca=euc_a, eucb=euc_b, rico=rico, ri=ri)
    a = _invoice(w, "euca", "ri")              # a Eucalyptus rep always sells for Eucalyptus
    b = _invoice(w, "eucb", "euc")
    c = _invoice(w, "rico", "ri")
    with db.session_scope() as s:
        assert s.get(Invoice, a).department_id == w["euc"]
        seen = {i.id for i in invoicing.list_invoices(s, euc_a)}
        assert seen == {a, b}                                # colleague's too, not Ri and Co's
        assert {i.id for i in invoicing.list_invoices(s, rico)} == {c}
        assert {i.id for i in invoicing.list_invoices(s, w["manager"])} >= {a, b, c}
        orders = {o.id for o in sales.list_orders(s, rico)}
        assert orders == {s.get(Invoice, c).order_id}
        with pytest.raises(NotFound):
            invoicing.get_invoice(s, rico, a)
        with pytest.raises(NotFound):
            invoicing.record_payment(s, rico, a, amount=100)


def test_account_locks_after_wrong_passwords(world):
    for _ in range(users.MAX_FAILED_LOGINS):
        with pytest.raises(users.AuthenticationError):
            with db.session_scope() as s:
                users.authenticate(s, "sales", "wrong-pass1")
    with pytest.raises(users.AuthenticationError, match="locked"):
        with db.session_scope() as s:
            users.authenticate(s, "sales", "Passw0rd1")     # right password, still locked
    with db.session_scope() as s:
        user = s.query(User).filter_by(username="sales").one()
        # the lock does not wear off: only an Admin can lift it
        user.locked_until -= dt.timedelta(days=30)
        uid = user.id
    with pytest.raises(users.AuthenticationError, match="locked"), db.session_scope() as s:
        users.authenticate(s, "sales", "Passw0rd1")
    with db.session_scope() as s:
        with pytest.raises(Exception):
            users.unlock_user(s, world["manager"], uid)      # Admins only
    with db.session_scope() as s:
        users.unlock_user(s, world["admin"], uid)
    with db.session_scope() as s:
        users.authenticate(s, "sales", "Passw0rd1")
    with db.session_scope() as s:                          # a password reset also unlocks
        user = s.get(User, uid)
        user.locked_until, user.failed_logins = dt.datetime(2026, 1, 1), 5
    with db.session_scope() as s:
        users.reset_password(s, world["admin"], uid, "NewPassw0rd")
    with db.session_scope() as s:
        users.authenticate(s, "sales", "NewPassw0rd")


def test_low_stock_ignores_expired_and_held(world):
    w = world
    stock(w["pcm"], w["ygn"], "OLD", 5, 50)       # expires in 5 days: on hand, not sellable
    with db.session_scope() as s:
        catalog.save_settings(s, w["admin"], {"min_shelf_life_days": 30})
        low = {r.product_id: r for r in reports.low_stock(s, w["admin"])}
        assert w["pcm"] in low and low[w["pcm"]].on_hand == 50 and low[w["pcm"]].sellable == 0


def test_order_attachments(world):
    w = world
    inv_id = _invoice(w)
    with db.session_scope() as s:
        oid = s.get(Invoice, inv_id).order_id
        with pytest.raises(ValidationError):
            sales.add_attachment(s, w["sales"], oid, "virus.exe", b"x")
        with pytest.raises(ValidationError):
            sales.add_attachment(s, w["sales"], oid, "big.pdf", b"x" * (sales.MAX_ATTACHMENT_BYTES + 1))
        aid = sales.add_attachment(s, w["sales"], oid, "C:\\scans\\customer PO.pdf", b"%PDF-1.4 hi").id
    with db.session_scope() as s:
        assert sales.get_attachment(s, w["sales"], aid) == ("customer PO.pdf", b"%PDF-1.4 hi")
        o = sales.list_orders(s, w["sales"])[0]
        assert len(o.attachments) == 1 and sales.payment_label(o, dt.date.today()) == "Unpaid"
        with pytest.raises(Exception):                    # no right to change orders
            sales.remove_attachment(s, w["warehouse"], aid)
    with db.session_scope() as s:
        sales.remove_attachment(s, w["manager"], aid)
    with db.session_scope() as s:
        assert sales.list_orders(s, w["sales"])[0].attachments == []


def test_burmese_amount_in_words():
    from ecl_inventory.numwords import amount_in_burmese, int_to_burmese
    assert int_to_burmese(250000) == "နှစ်သိန်းငါးသောင်း"
    assert int_to_burmese(1250) == "တစ်ထောင့်နှစ်ရာ့ငါးဆယ်"
    assert int_to_burmese(12_000_000) == "တစ်ကုဋေနှစ်သန်း"
    assert amount_in_burmese(Decimal(48300)) == "ကျပ် လေးသောင်းရှစ်ထောင့်သုံးရာ တိတိ"


def test_invoice_pdf_with_mmqr_and_dormant_burmese(world, monkeypatch):
    from ecl_inventory import invoice_pdf
    from ecl_inventory.invoice_pdf import invoice_pdf_bytes
    from ecl_inventory.services.common import get_settings
    w = world
    inv_id = _invoice(w)
    # a tiny valid PNG for the MMQR image
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (60, 60), "white").save(buf, "PNG")
    png = buf.getvalue()
    with db.session_scope() as s:
        st = get_settings(s)
        st.mmqr_png = png
        st.address_my = "ရန်ကုန်မြို့"
        inv = s.get(Invoice, inv_id)
        en = invoice_pdf_bytes(inv, st)
        off = invoice_pdf_bytes(inv, st, language="my")      # Burmese is switched off in 0.2
        monkeypatch.setattr(invoice_pdf, "BURMESE_INVOICES", True)
        my = invoice_pdf_bytes(inv, st, language="my")
    assert en.startswith(b"%PDF") and my.startswith(b"%PDF")
    assert b"Padauk" not in off
    assert b"Padauk" in my                                  # Myanmar font embedded
    assert len(my) > len(en)
    with db.session_scope() as s:                          # a broken picture never blocks invoicing
        st = get_settings(s)
        st.mmqr_png = st.logo_png = b"not an image"
        assert invoice_pdf_bytes(s.get(Invoice, inv_id), st).startswith(b"%PDF")


def test_cancel_invoice_returns_stock_and_drops_out_of_figures(world):
    w = world
    inv_id = _invoice(w)
    t = dt.date.today()
    with db.session_scope() as s:
        before = inventory.available_to_sell(s, w["pcm"], w["ygn"])
        assert reports.sales_by(s, w["manager"], t, t)[0].quantity == 2
        with pytest.raises(Exception):                       # Sales staff cannot cancel
            invoicing.cancel_invoice(s, w["sales"], inv_id, "typo")
    with db.session_scope() as s:
        invoicing.record_payment(s, w["sales"], inv_id, amount=500)
    with pytest.raises(ValidationError, match="Void the payments"), db.session_scope() as s:
        invoicing.cancel_invoice(s, w["manager"], inv_id, "wrong customer")
    with db.session_scope() as s:
        pid = s.query(Payment).filter_by(invoice_id=inv_id).one().id
        invoicing.void_payment(s, w["manager"], pid, "entered twice")
    with pytest.raises(ValidationError, match="reason"), db.session_scope() as s:
        invoicing.cancel_invoice(s, w["manager"], inv_id, " ")
    with db.session_scope() as s:
        invoicing.cancel_invoice(s, w["manager"], inv_id, "wrong customer")
    with db.session_scope() as s:
        inv = s.get(Invoice, inv_id)
        assert inv.status_on(t) == "CANCELLED" and inv.balance == 0 and inv.order.status == "CANCELLED"
        assert sales.payment_label(inv.order, t) == "Cancelled"
        assert inventory.available_to_sell(s, w["pcm"], w["ygn"]) == before + 2
        moves = s.query(StockMovement).filter_by(movement_type=inventory.MovementType.INVOICE_CANCELLED).all()
        assert [m.quantity for m in moves] == [2]
        assert reports.sales_by(s, w["manager"], t, t) == []
        assert reports.aged_receivables(s, w["manager"]) == []
        assert reports.dashboard(s, w["manager"]).outstanding_total == 0
        assert [i.id for i in invoicing.list_invoices(s, w["manager"], "CANCELLED")] == [inv_id]
        assert invoicing.list_invoices(s, w["manager"], "UNPAID") == []
        with pytest.raises(ValidationError):
            invoicing.record_payment(s, w["sales"], inv_id, amount=1)
        with pytest.raises(ValidationError, match="already"):
            invoicing.cancel_invoice(s, w["manager"], inv_id, "again")


def test_invoice_status_filter_matches_status(world):
    w = world
    ids = [_invoice(w, dept="euc") for _ in range(3)]
    with db.session_scope() as s:
        invoicing.record_payment(s, w["sales"], ids[1], amount=500)
        invoicing.record_payment(s, w["sales"], ids[2], amount=2000)
        s.get(Invoice, ids[0]).due_date = dt.date.today() - dt.timedelta(days=1)
    with db.session_scope() as s:
        t = dt.date.today()
        for st in invoicing.INVOICE_STATUSES:
            got = {i.id for i in invoicing.list_invoices(s, w["manager"], st)}
            assert got == {i for i in ids if s.get(Invoice, i).status_on(t) == st}, st


def test_change_batches_at_picking(world):
    w = world
    early = stock(w["pcm"], w["ygn"], "EARLY", 100, 5)
    late = stock(w["pcm"], w["ygn"], "LATE", 300, 20)
    with db.session_scope() as s:
        o = sales.save_order(s, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
                             lines=[SOLineInput(w["pcm"], 8)], department_id=w["euc"])
        sales.approve_order(s, w["manager"], o.id)
        line_id, oid = o.lines[0].id, o.id
    with db.session_scope() as s:
        _line, choices = sales.batch_choices(s, w["warehouse"], line_id)
        assert [(c.batch_no, c.free, c.current) for c in choices] == [("EARLY", 5, 5), ("LATE", 20, 3)]
        with pytest.raises(ValidationError, match="add up"):
            sales.change_batches(s, w["warehouse"], line_id, {late: 5})
    with db.session_scope() as s:
        sales.change_batches(s, w["warehouse"], line_id, {late: 8})
    with db.session_scope() as s:
        assert (s.get(StockLevel, early).reserved, s.get(StockLevel, late).reserved) == (0, 8)
    with pytest.raises(InsufficientStock), db.session_scope() as s:
        sales.change_batches(s, w["warehouse"], line_id, {early: 8})       # only 5 in that batch
    with db.session_scope() as s:
        sales.mark_picked(s, w["warehouse"], oid)
    with pytest.raises(ValidationError, match="approved"), db.session_scope() as s:
        sales.change_batches(s, w["warehouse"], line_id, {early: 5, late: 3})
    with db.session_scope() as s:
        sales.dispatch(s, w["warehouse"], oid)
        inv = invoicing.create_invoice(s, w["sales"], oid)
        assert [(l.batch_no, l.quantity) for l in inv.lines] == [("LATE", 8)]
