"""First-run setup and optional demo data."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy.orm import Session

from .security import CurrentUser, Role
from .services import catalog, invoicing, purchasing, sales, users
from .services.common import get_settings, today

PLACEHOLDER_SETTINGS = {
    "company_name": "EOS Distribution",
    "address": "No. [000], [Street Name], North Dagon Township\nYangon, Myanmar",
    "phone": "+95 [0 0000 0000]",
    "email": "accounts@[company-domain].com",
    "website": "",
    "registration_no": "[Company Registration No.]",
    "tax_id": "[Taxpayer ID]",
    "bank_details": "Bank: [Bank Name]\nAccount name: EOS Distribution\n"
                    "Account no.: [0000 0000 0000]\nBranch: [Branch]",
    "invoice_footer": "Thank you for your business. Goods remain the property of EOS Distribution "
                      "until paid in full.",
}

# The company's real structure, created on first setup (addresses are placeholders).
DEPARTMENTS = [("RICO", "Ri and Co"), ("EUC", "Eucalyptus")]
WAREHOUSES = [
    # code, name, address, official
    ("ND-MAIN", "North Dagon Main", "[Address], North Dagon Township\nYangon", True),
    ("ND-MIN1", "North Dagon Minor 1", "[Address], North Dagon Township\nYangon", False),
    ("ND-MIN2", "North Dagon Minor 2", "[Address], North Dagon Township\nYangon", False),
    ("PTN", "Pathein", "[Address]\nPathein, Ayeyarwady Region", False),
    ("MDY", "Mandalay", "[Address]\nMandalay, Mandalay Region", False),
]


def bootstrap(session: Session, admin_username: str, admin_password: str,
              admin_full_name: str = "System Administrator",
              standard_setup: bool = True) -> CurrentUser:
    """First run: company settings, the first Admin, and (by default) the company's
    departments and warehouses."""
    settings = get_settings(session)
    for k, v in PLACEHOLDER_SETTINGS.items():
        if not getattr(settings, k) or getattr(settings, k) == "Eucalyptus Co.Ltd":
            setattr(settings, k, v)
    if users.user_count(session):
        raise RuntimeError("Users already exist; bootstrap is only for an empty database.")
    admin = users.to_current(users.create_user(
        session, None, username=admin_username, full_name=admin_full_name, role=Role.ADMIN,
        password=admin_password, must_change_password=False))
    session.flush()
    if standard_setup:
        for code, name in DEPARTMENTS:
            catalog.save_department(session, admin, {"code": code, "name": name})
        for code, name, address, official in WAREHOUSES:
            catalog.save_warehouse(session, admin, {"code": code, "name": name, "address": address,
                                                    "is_official": official})
    return admin


DEMO_PASSWORD = "test1234"


# Trial staff: two sales reps per department. Names are deliberately placeholders.
DEMO_STAFF = [
    ("manager", "Sample Manager", Role.MANAGER),
    ("rico1", "Ri and Co Rep 1 (sample)", Role.SALES),
    ("rico2", "Ri and Co Rep 2 (sample)", Role.SALES),
    ("euc1", "Eucalyptus Rep 1 (sample)", Role.SALES),
    ("euc2", "Eucalyptus Rep 2 (sample)", Role.SALES),
    ("warehouse", "Warehouse Staff (sample)", Role.WAREHOUSE),
]


DEMO_DEPARTMENT = {"rico1": "RICO", "rico2": "RICO", "euc1": "EUC", "euc2": "EUC"}

TRIAL_START = dt.date(2026, 4, 1)      # sample history begins here

# Products: (sku, name, generic, strength, form, pack, category, price, cost, tax %, reorder, department)
DEMO_PRODUCTS = [
    ("PCM500", "Paracetamol", "Paracetamol", "500 mg", "Tablet", "10 x 10 tablets", "Analgesic", 4500, 3200, 0, 150, "EUC"),
    ("IBU400", "Ibuprofen", "Ibuprofen", "400 mg", "Tablet", "10 x 10 tablets", "Analgesic", 5600, 3900, 0, 100, "EUC"),
    ("ORS", "Oral Rehydration Salts", "ORS", "20.5 g", "Sachet", "Box of 50 sachets", "Rehydration", 15000, 11000, 0, 40, "EUC"),
    ("VITC", "Vitamin C", "Ascorbic acid", "1000 mg", "Effervescent", "Tube of 20", "Supplement", 3800, 2500, 5, 100, "EUC"),
    ("ZNC20", "Zinc Sulfate", "Zinc sulfate", "20 mg", "Dispersible tablet", "10 x 10 tablets", "Supplement", 4200, 2800, 0, 60, "EUC"),
    ("CTZ10", "Cetirizine", "Cetirizine HCl", "10 mg", "Tablet", "10 x 10 tablets", "Antihistamine", 5200, 3600, 0, 60, "EUC"),
    ("SAN500", "Hand Sanitiser", "Ethanol 70%", "500 ml", "Gel", "Bottle", "Consumable", 7000, 4800, 5, 40, "EUC"),
    ("AMX500", "Amoxicillin", "Amoxicillin trihydrate", "500 mg", "Capsule", "10 x 10 capsules", "Antibiotic", 12500, 9000, 0, 60, "RICO"),
    ("AZI500", "Azithromycin", "Azithromycin dihydrate", "500 mg", "Tablet", "1 x 3 tablets", "Antibiotic", 9500, 6600, 0, 50, "RICO"),
    ("CFX500", "Cefuroxime", "Cefuroxime axetil", "500 mg", "Tablet", "1 x 10 tablets", "Antibiotic", 18500, 13200, 0, 30, "RICO"),
    ("MET500", "Metformin", "Metformin HCl", "500 mg", "Tablet", "10 x 10 tablets", "Antidiabetic", 8800, 6100, 0, 80, "RICO"),
    ("AML5", "Amlodipine", "Amlodipine besylate", "5 mg", "Tablet", "3 x 10 tablets", "Cardiovascular", 6200, 4100, 0, 60, "RICO"),
    ("LOS50", "Losartan", "Losartan potassium", "50 mg", "Tablet", "3 x 10 tablets", "Cardiovascular", 7400, 5000, 0, 60, "RICO"),
    ("OMP20", "Omeprazole", "Omeprazole", "20 mg", "Capsule", "10 x 10 capsules", "Gastrointestinal", 6900, 4700, 0, 80, "RICO"),
    ("SAL100", "Salbutamol Inhaler", "Salbutamol sulfate", "100 mcg", "Inhaler", "200 doses", "Respiratory", 11500, 8200, 0, 30, "RICO"),
]

# Where sales are shipped from (share of invoices) and how often each warehouse is restocked.
DEMO_WAREHOUSE_SHARE = {"ND-MAIN": 0.42, "ND-MIN1": 0.14, "ND-MIN2": 0.12, "PTN": 0.14, "MDY": 0.18}


def _month_starts(first: dt.date, last: dt.date) -> list[dt.date]:
    out, d = [], first.replace(day=1)
    while d <= last:
        out.append(d)
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def _utc(day: dt.date, hour: int, minute: int) -> dt.datetime:
    """A Myanmar office time on ``day``, as stored (UTC, Myanmar is UTC+6:30)."""
    return dt.datetime.combine(day, dt.time(hour, minute)) - dt.timedelta(hours=6, minutes=30)


def load_demo_data(session: Session, admin: CurrentUser, progress=None) -> None:
    """Trial data set: sales, purchases and stock from April 2026 to today on made-up records,
    so every screen and chart has content while the company tries the software. Stock is
    held in all five warehouses and sold from each of them. Marks the database as a trial
    database (banner in both apps). Every sample login uses the password ``DEMO_PASSWORD``."""
    import math
    import random

    from sqlalchemy import func, select

    from .models import Batch, Department, Invoice, PurchaseOrder, SalesOrder, StockMovement, Warehouse
    from .services import inventory

    rng = random.Random(7)
    staff = {}
    for uname, full, role in DEMO_STAFF:
        staff[uname] = users.create_user(
            session, admin, username=uname, full_name=full, role=role, password=DEMO_PASSWORD,
            must_change_password=False)
    wh = {w.code: w for w in session.scalars(select(Warehouse))}
    dept = {d.code: d for d in session.scalars(select(Department))}
    for uname, code in DEMO_DEPARTMENT.items():            # each rep sells for one department
        staff[uname].department_id = dept[code].id
    session.flush()
    staff = {k: users.to_current(u) for k, u in staff.items()}

    pmap, product_dept = {}, {}
    for sku, name, generic, strength, form, pack, cat, price, cost, tax, reorder, d in DEMO_PRODUCTS:
        pmap[sku] = catalog.save_product(session, admin, {
            "sku": sku, "name": name, "generic_name": generic, "strength": strength,
            "dosage_form": form, "pack_size": pack, "unit": "Box", "category": cat,
            "manufacturer": "[Manufacturer]", "sell_price": price, "cost_price": cost, "tax_rate": tax,
            "reorder_level": reorder, "storage_conditions": "Store below 30°C",
        })
        product_dept[sku] = d
    cost_of = {r[0]: r[8] for r in DEMO_PRODUCTS}

    suppliers = [
        ("AUS", "Austere Pharmaceuticals", "India"),
        ("PBS", "Protech Biosystems Pvt. Ltd.", "India"),
        ("ZHC", "Zenith Health Care Ltd.", "India"),
        ("CSP", "Chinsri Pharmaceuticals", "Thailand"),
        ("REX", "Ronak Exim Private Limited", "India"),
        ("RBH", "Ravenbhel Healthcare Pvt. Ltd.", "India"),
        ("SCI", "Salud Care (I) Pvt. Ltd.", "India"),
    ]
    smap = {}
    for code, name, country in suppliers:
        smap[code] = catalog.save_supplier(session, admin, {
            "code": code, "name": name, "contact_person": "[Contact name]", "phone": "[Phone]",
            "email": f"orders@{code.lower()}.example", "address": f"[Supplier address]\n{country}"})
    # Who supplies what (each product has one usual supplier)
    supplier_of = {"PCM500": "AUS", "IBU400": "AUS", "CTZ10": "AUS", "ORS": "ZHC", "VITC": "CSP",
                   "ZNC20": "CSP", "SAN500": "ZHC", "AMX500": "PBS", "AZI500": "PBS", "CFX500": "SCI",
                   "MET500": "REX", "AML5": "RBH", "LOS50": "RBH", "OMP20": "SCI", "SAL100": "REX"}

    # Example customers for the trial (not real records: addresses and contacts are placeholders)
    custs = [
        ("C001", "Asia Royal Hospital", "Hospital", "Yangon", 45, 1.4),
        ("C002", "Aung Yadanar Hospital", "Hospital", "Yangon", 45, 0.9),
        ("C003", "Shwe Ohh Pharmacy", "Pharmacy", "Yangon", 30, 1.2),
        ("C004", "Sakura Hospital", "Hospital", "Yangon", 45, 1.0),
        ("C005", "Ar Yu International Hospital", "Hospital", "Yangon", 30, 1.1),
        ("C006", "Grand Hantha International Hospital", "Hospital", "Yangon", 45, 0.8),
        ("C007", "Victoria Hospital", "Hospital", "Yangon", 30, 0.7),
    ]
    cmap = {}
    for i, (code, name, ctype, city, terms, _w) in enumerate(custs, start=1):
        cmap[code] = catalog.save_customer(session, admin, {
            "code": code, "name": name, "customer_type": ctype, "contact_person": "[Contact name]",
            "phone": f"+95 9 000 000 {i:03d}", "billing_address": f"[Street address]\n{city}",
            "payment_terms_days": terms, "email": f"accounts@{code.lower()}.example",
        })
    cust_codes = [c[0] for c in custs]
    cust_weights = [c[5] for c in custs]

    t = today()
    first = TRIAL_START if t >= TRIAL_START + dt.timedelta(days=60) else t - dt.timedelta(days=240)
    months = _month_starts(first, t)

    # --- plan the sales first, so purchases can be sized to cover them ------------------------
    reps = {"RICO": ["rico1", "rico2"], "EUC": ["euc1", "euc2"]}
    weight = {"rico1": 1.3, "rico2": 0.8, "euc1": 1.1, "euc2": 0.7}
    wh_codes = list(DEMO_WAREHOUSE_SHARE)
    wh_weights = list(DEMO_WAREHOUSE_SHARE.values())
    plan: dict[dt.date, list] = {m: [] for m in months}
    for mi, m in enumerate(months):
        last = min(t, _month_starts(m, m + dt.timedelta(days=40))[-1] - dt.timedelta(days=1))
        growth = 1 + 0.04 * mi                                   # the business grows a little
        current = m == months[-1]
        for d, sps in reps.items():
            skus = [k for k, v in product_dept.items() if v == d]
            for sp in sps:
                n = (max(2, round((last - m).days / 7)) if current
                     else rng.randint(3, 6))
                for _ in range(n):
                    day = m + dt.timedelta(days=rng.randint(0, (last - m).days))
                    picks = rng.sample(skus, k=rng.randint(1, 4))
                    lines = [(k, max(2, int(rng.randint(4, 30) * weight[sp] * growth)),
                              rng.choice([0, 0, 0, 0, 5, 10])) for k in picks]
                    plan[m].append((day, sp, d, rng.choices(cust_codes, cust_weights)[0],
                                    rng.choices(wh_codes, wh_weights)[0], lines))
        plan[m].sort(key=lambda r: (r[0], r[1]))

    def demand(ms: list[dt.date], code: str) -> dict[str, int]:
        need: dict[str, int] = {}
        for m in ms:
            for _day, _sp, _d, _c, w, lines in plan.get(m, []):
                if w == code:
                    for k, q, _disc in lines:
                        need[k] = need.get(k, 0) + q
        return need

    # --- purchases + sales, month by month -----------------------------------------------------
    po_dates: dict[int, tuple[dt.date, dt.date | None]] = {}     # po id -> (ordered, received)
    batch_seq: dict[str, int] = {}

    def batch_no(sku: str, on: dt.date) -> str:
        batch_seq[sku] = batch_seq.get(sku, 0) + 1
        return f"{sku[:3]}{on:%y%m}{batch_seq[sku]:02d}"

    def purchase(sup: str, need: dict[str, int], ordered: dt.date, received: dt.date) -> None:
        """A purchase order to the main warehouse, received in full on ``received``."""
        items = [(k, int(math.ceil(q / 10.0)) * 10) for k, q in sorted(need.items()) if q > 0]
        if not items:
            return
        po = purchasing.save_purchase_order(
            session, admin, supplier_id=smap[sup].id, warehouse_id=wh["ND-MAIN"].id,
            lines=[purchasing.POLineInput(pmap[k].id, q, cost_of[k]) for k, q in items],
            expected_date=ordered + dt.timedelta(days=10),
            supplier_ref=f"{sup}-INV-{ordered:%y%m}{len(po_dates) + 1:02d}")
        purchasing.approve_purchase_order(session, admin, po.id)
        po_dates[po.id] = (ordered, received)
        ln = {x.product_id: x.id for x in po.lines}
        purchasing.receive_purchase_order(session, admin, po.id, [
            purchasing.ReceiptInput(
                ln[pmap[k].id], q, batch_no(k, received),
                max(received + dt.timedelta(days=30 * rng.randint(15, 30)), t + dt.timedelta(days=150)),
                received - dt.timedelta(days=rng.randint(30, 120)))
            for k, q in items])

    def send(code: str, need: dict[str, int], on: dt.date) -> None:
        """Transfer stock from the main warehouse to a branch, oldest expiry first."""
        before = session.scalar(select(func.max(StockMovement.id))) or 0
        for k, q in sorted(need.items()):
            left = int(math.ceil(q * 1.5 / 10.0)) * 10 + 20
            for r in sorted(inventory.list_stock(session, admin, warehouse_id=wh["ND-MAIN"].id,
                                                 product_id=pmap[k].id), key=lambda r: r.expiry_date):
                n = min(left, r.quantity - r.reserved)
                if n > 0:
                    inventory.transfer_stock(session, admin, r.stock_level_id, wh[code].id, n,
                                             "Monthly stock distribution")
                    left -= n
                if left <= 0:
                    break
        when = _utc(on, 15, 0)
        for mv in session.scalars(select(StockMovement).where(StockMovement.id > before)):
            mv.timestamp = when

    # The main warehouse buys from each supplier every second month (two months' need for the
    # whole company, plus a margin); branches are stocked by transfer from the main warehouse.
    sup_codes = [c for c, _n, _c in suppliers]
    branches = [c for c in wh_codes if c != "ND-MAIN"]
    reasons = ["Prompt / cash payment", "Bulk / volume order", "Contract price (hospital / tender)",
               "Loyal customer"]
    invoices: list[tuple[int, dt.date, int]] = []
    for mi, m in enumerate(months):
        if progress:
            progress(f"Sample data: {m:%B %Y} ({mi + 1} of {len(months)} months)")
        ordered = m - dt.timedelta(days=12 if mi == 0 else 6)
        total: dict[str, float] = {}
        for mm in months[mi:mi + 2]:                     # what leaves the main warehouse
            for code in wh_codes:
                for k, q in demand([mm], code).items():
                    out = q * 1.5 if code == "ND-MAIN" else math.ceil(q * 1.5 / 10.0) * 10 + 20
                    total[k] = total.get(k, 0) + out
        for si, sup in enumerate(sup_codes):
            if mi == 0 or (si + mi) % 2 == 0:
                need = {k: q * (1.3 if mi == 0 else 1.1) + 40 for k, q in total.items()
                        if supplier_of[k] == sup}
                purchase(sup, need, ordered, ordered + dt.timedelta(days=rng.randint(3, 6)))
        for code in branches:
            send(code, demand([m], code), m - dt.timedelta(days=1))
        for day, sp, d, cust, code, lines in plan[m]:
            extra = rng.random() < 0.15
            inv = invoicing.quick_invoice(
                session, staff[sp], department_id=dept[d].id, warehouse_id=wh[code].id,
                customer_id=cmap[cust].id, issue_date=day,
                lines=[sales.SOLineInput(pmap[k].id, q, disc) for k, q, disc in lines],
                extra_discount_type="pct" if extra else "", extra_discount_value=2 if extra else 0,
                discount_reason=rng.choice(reasons) if extra else "")
            invoices.append((inv.id, day, len(months) - 1 - mi))

    # Payments: older invoices are mostly paid (a few left overdue), recent ones partly.
    for inv_id, day, months_ago in invoices:
        inv = session.get(Invoice, inv_id)
        r = rng.random()
        if months_ago >= 2 and r < 0.95 or months_ago == 1 and r < 0.45 or months_ago == 0 and r < 0.15:
            invoicing.record_payment(session, admin, inv_id, amount=inv.total,
                                     payment_date=min(t, day + dt.timedelta(days=rng.randint(7, 40))),
                                     method=rng.choice(["Bank transfer", "Bank transfer", "Cheque", "Cash"]),
                                     reference=f"BANK-{inv_id:05d}")
        elif months_ago >= 1 and r < 0.97:
            invoicing.record_payment(session, admin, inv_id, amount=(inv.total / 2).quantize(Decimal("1")),
                                     payment_date=min(t, day + dt.timedelta(days=25)), method="Cash")

    # Short-dated lots bought at a discount: they show in the "expiring soon" lists.
    for code, sku, qty, days in [("ND-MAIN", "PCM500", 120, 45), ("ND-MIN1", "CTZ10", 80, 70),
                                 ("MDY", "VITC", 150, 85), ("PTN", "ORS", 40, 30)]:
        po = purchasing.save_purchase_order(
            session, admin, supplier_id=smap[supplier_of[sku]].id, warehouse_id=wh[code].id,
            lines=[purchasing.POLineInput(pmap[sku].id, qty, int(cost_of[sku] * 0.6))],
            supplier_ref=f"{supplier_of[sku]}-SHORT-{sku}", notes="Short-dated stock at a discount")
        purchasing.approve_purchase_order(session, admin, po.id)
        purchasing.receive_purchase_order(session, admin, po.id, [purchasing.ReceiptInput(
            po.lines[0].id, qty, batch_no(sku, t), t + dt.timedelta(days=days))])
        po_dates[po.id] = (t - dt.timedelta(days=5), t - dt.timedelta(days=3))

    # Purchase orders still in progress
    partial = purchasing.save_purchase_order(            # partly received
        session, admin, supplier_id=smap["PBS"].id, warehouse_id=wh["ND-MAIN"].id, lines=[
            purchasing.POLineInput(pmap["AMX500"].id, 400, 9000),
            purchasing.POLineInput(pmap["AZI500"].id, 300, 6600)],
        expected_date=t + dt.timedelta(days=7), supplier_ref="PBS-INV-PART")
    purchasing.approve_purchase_order(session, admin, partial.id)
    purchasing.receive_purchase_order(session, admin, partial.id, [purchasing.ReceiptInput(
        partial.lines[0].id, 250, batch_no("AMX500", t), t + dt.timedelta(days=720))])
    po_dates[partial.id] = (t - dt.timedelta(days=4), t - dt.timedelta(days=1))
    for sup, code, items, days in [("REX", "MDY", [("MET500", 300), ("SAL100", 60)], 10),
                                   ("SCI", "PTN", [("OMP20", 200), ("CFX500", 80)], 14)]:
        po = purchasing.save_purchase_order(             # approved, waiting for delivery
            session, admin, supplier_id=smap[sup].id, warehouse_id=wh[code].id,
            lines=[purchasing.POLineInput(pmap[k].id, q, cost_of[k]) for k, q in items],
            expected_date=t + dt.timedelta(days=days))
        purchasing.approve_purchase_order(session, admin, po.id)
        po_dates[po.id] = (t - dt.timedelta(days=2), None)
    po = purchasing.save_purchase_order(                 # draft for the manager to approve
        session, admin, supplier_id=smap["AUS"].id, warehouse_id=wh["ND-MIN2"].id, lines=[
            purchasing.POLineInput(pmap["PCM500"].id, 200, 3200),
            purchasing.POLineInput(pmap["IBU400"].id, 150, 3900),
            purchasing.POLineInput(pmap["SAN500"].id, 50, 4800)],
        expected_date=t + dt.timedelta(days=14))
    po_dates[po.id] = (t, None)
    po = purchasing.save_purchase_order(                 # cancelled
        session, admin, supplier_id=smap["RBH"].id, warehouse_id=wh["PTN"].id,
        lines=[purchasing.POLineInput(pmap["LOS50"].id, 100, 5000)],
        notes="Cancelled: supplier could not deliver in time")
    purchasing.approve_purchase_order(session, admin, po.id)
    purchasing.cancel_purchase_order(session, admin, po.id)
    po_dates[po.id] = (t, None)

    # Orders in each workflow state
    def order(cust, lines, ref="", sp="euc1", d="EUC", code="ND-MAIN", notes=""):
        return sales.save_order(session, staff[sp], customer_id=cmap[cust].id, warehouse_id=wh[code].id,
                                lines=[sales.SOLineInput(pmap[k].id, q, disc) for k, q, disc in lines],
                                customer_ref=ref, department_id=dept[d].id, notes=notes)

    o = order("C001", [("CTZ10", 20, 0), ("PCM500", 15, 0)], "PO-0458")
    sales.approve_order(session, staff["manager"], o.id)
    sales.mark_picked(session, staff["warehouse"], o.id)
    sales.dispatch(session, staff["warehouse"], o.id)            # ready to invoice
    o = order("C005", [("ORS", 10, 0), ("ZNC20", 25, 0)], code="MDY", sp="euc2")
    sales.approve_order(session, staff["manager"], o.id)
    sales.mark_picked(session, staff["warehouse"], o.id)         # ready to dispatch
    o = order("C003", [("AMX500", 30, 0), ("MET500", 5, 0)], sp="rico1", d="RICO")
    sales.approve_order(session, staff["manager"], o.id)         # waiting to be picked
    order("C004", [("LOS50", 12, 0), ("AML5", 18, 0)], "SAK-1122", sp="rico1", d="RICO", code="PTN",
          notes="Deliver before 10am. Call the pharmacist (U Kyaw) on arrival.")  # draft
    order("C001", [("AMX500", 25, 0), ("MET500", 20, 2.5)], "PO-0461", sp="rico2", d="RICO")  # draft

    # Back-date the records so the history reads naturally.
    for po_id, (ordered, received) in po_dates.items():
        po = session.get(PurchaseOrder, po_id)
        po.order_date = ordered
        po.created_at = _utc(ordered, 9, 30)
        if po.approved_at:
            po.approved_at = _utc(ordered, 14, 0)
        if received:
            when = _utc(received, 11, 0)
            for mv in session.scalars(select(StockMovement).where(StockMovement.reference == po.number)):
                mv.timestamp = when
                session.get(Batch, mv.batch_id).created_at = when
    for inv_id, day, _ago in invoices:
        inv = session.get(Invoice, inv_id)
        so = session.get(SalesOrder, inv.order_id)
        so.order_date = day
        when = _utc(day, 10, 0)
        for mv in session.scalars(select(StockMovement).where(
                StockMovement.reference.in_([so.number, inv.number]))):
            mv.timestamp = when

    # Damaged goods: one return refunded, one waiting for the supplier, and boxes on hold.
    from .services import supplier_returns as sr_service
    received = list(session.scalars(select(PurchaseOrder).where(PurchaseOrder.status == "RECEIVED")
                                    .order_by(PurchaseOrder.id.desc())))[:6]
    made = []
    for po in received:
        rows = [r for r in sr_service.returnable_stock(session, admin, po.id) if r.free >= 30]
        if not rows:
            continue
        r = rows[0]
        if len(made) == 0:
            made.append(sr_service.create_return(
                session, admin, po.id, [sr_service.ReturnLineInput(r.stock_level_id, 12)],
                "Damaged on arrival", "Water damage on 12 boxes; supplier asked for photos"))
            inventory.set_hold(session, admin, r.stock_level_id, 6, "Crushed boxes, checking with supplier")
        elif len(made) == 1:
            made.append(sr_service.create_return(
                session, admin, po.id, [sr_service.ReturnLineInput(r.stock_level_id, 20)],
                "Wrong item / strength", "Delivered the wrong strength"))
            sr_service.settle(session, admin, made[-1].id, sr_service.SRStatus.REFUNDED,
                              made[-1].total, method="Bank transfer", reference="KBZ-TT-55120")
        else:
            break
    for i, ret in enumerate(made):                       # returned a few days after delivery
        ret.return_date = t - dt.timedelta(days=9 - i * 4)
        ret.created_at = _utc(ret.return_date, 15, 30)
        if ret.settled_date:
            ret.settled_date = t - dt.timedelta(days=2)
        for mv in session.scalars(select(StockMovement).where(StockMovement.reference == ret.number)):
            mv.timestamp = ret.created_at

    # Two products have run low, so the reorder alerts have something to show.
    for sku in ("CFX500", "SAL100"):
        on_hand = sum(r.quantity for r in inventory.list_stock(session, admin, product_id=pmap[sku].id))
        pmap[sku].reorder_level = int(math.ceil((on_hand + 25) / 10.0)) * 10

    settings = get_settings(session)
    settings.default_tax_rate = Decimal(0)
    settings.training_mode = True
    session.flush()
