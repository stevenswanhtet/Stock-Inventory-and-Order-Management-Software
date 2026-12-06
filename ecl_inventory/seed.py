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


def load_demo_data(session: Session, admin: CurrentUser) -> None:
    """Trial data set: a year of sales on made-up records, so every screen and chart has
    content while the company tries the software. Marks the database as a trial database
    (banner in both apps). Every sample login uses the password ``DEMO_PASSWORD``."""
    staff = {}
    for uname, full, role in DEMO_STAFF:
        staff[uname] = users.to_current(users.create_user(
            session, admin, username=uname, full_name=full, role=role, password=DEMO_PASSWORD,
            must_change_password=False))
    from .models import Department, Warehouse
    from sqlalchemy import select
    wh = {w.code: w for w in session.scalars(select(Warehouse))}
    dept = {d.code: d for d in session.scalars(select(Department))}
    wh1, wh2, wh3 = wh["ND-MAIN"], wh["ND-MIN1"], wh["PTN"]

    products = [
        ("PCM500", "Paracetamol", "Paracetamol", "500 mg", "Tablet", "10 x 10 tablets", "Analgesic", "[Manufacturer]", 4500, 3200, 0, 100),
        ("AMX500", "Amoxicillin", "Amoxicillin trihydrate", "500 mg", "Capsule", "10 x 10 capsules", "Antibiotic", "[Manufacturer]", 12500, 9000, 0, 50),
        ("MET500", "Metformin", "Metformin HCl", "500 mg", "Tablet", "10 x 10 tablets", "Antidiabetic", "[Manufacturer]", 8800, 6100, 0, 60),
        ("AML5", "Amlodipine", "Amlodipine besylate", "5 mg", "Tablet", "3 x 10 tablets", "Cardiovascular", "[Manufacturer]", 6200, 4100, 0, 40),
        ("ORS", "Oral Rehydration Salts", "ORS", "20.5 g", "Sachet", "Box of 50 sachets", "Rehydration", "[Manufacturer]", 15000, 11000, 0, 30),
        ("VITC", "Vitamin C", "Ascorbic acid", "1000 mg", "Effervescent", "Tube of 20", "Supplement", "[Manufacturer]", 3800, 2500, 5, 80),
        ("CTZ10", "Cetirizine", "Cetirizine HCl", "10 mg", "Tablet", "10 x 10 tablets", "Antihistamine", "[Manufacturer]", 5200, 3600, 0, 50),
        ("SAN500", "Hand Sanitiser", "Ethanol 70%", "500 ml", "Gel", "Bottle", "Consumable", "[Manufacturer]", 7000, 4800, 5, 20),
    ]
    pmap = {}
    for sku, name, generic, strength, form, pack, cat, mfr, price, cost, tax, reorder in products:
        p = catalog.save_product(session, admin, {
            "sku": sku, "name": name, "generic_name": generic, "strength": strength,
            "dosage_form": form, "pack_size": pack, "unit": "Box", "category": cat,
            "manufacturer": mfr, "sell_price": price, "cost_price": cost, "tax_rate": tax,
            "reorder_level": reorder, "storage_conditions": "Store below 30°C",
        })
        pmap[sku] = p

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
    sup1, sup2 = smap["AUS"], smap["ZHC"]

    # Example customers for the trial (not real records: addresses and contacts are placeholders)
    custs = [
        ("C001", "Asia Royal Hospital", "Hospital", "Yangon", 45),
        ("C002", "Aung Yadanar Hospital", "Hospital", "Yangon", 45),
        ("C003", "Shwe Ohh Pharmacy", "Pharmacy", "Yangon", 30),
        ("C004", "Sakura Hospital", "Hospital", "Yangon", 45),
        ("C005", "Ar Yu International Hospital", "Hospital", "Yangon", 30),
        ("C006", "Grand Hantha International Hospital", "Hospital", "Yangon", 45),
        ("C007", "Victoria Hospital", "Hospital", "Yangon", 30),
    ]
    cmap = {}
    for i, (code, name, ctype, city, terms) in enumerate(custs, start=1):
        cmap[code] = catalog.save_customer(session, admin, {
            "code": code, "name": name, "customer_type": ctype, "contact_person": "[Contact name]",
            "phone": f"+95 9 000 000 {i:03d}", "billing_address": f"[Street address]\n{city}",
            "payment_terms_days": terms, "email": f"accounts@{code.lower()}.example",
        })

    t = today()
    # Purchase orders -> received stock with batches/expiry (enough for a year of sales)
    po1 = purchasing.save_purchase_order(session, admin, supplier_id=sup1.id, warehouse_id=wh1.id, lines=[
        purchasing.POLineInput(pmap["PCM500"].id, 3000, 3200),
        purchasing.POLineInput(pmap["AMX500"].id, 1500, 9000),
        purchasing.POLineInput(pmap["CTZ10"].id, 1500, 3600),
    ], supplier_ref="AUS-INV-0001")
    purchasing.approve_purchase_order(session, admin, po1.id)
    l = {ln.product_id: ln.id for ln in po1.lines}
    purchasing.receive_purchase_order(session, admin, po1.id, [
        purchasing.ReceiptInput(l[pmap["PCM500"].id], 400, "PCM2401", t + dt.timedelta(days=60)),
        purchasing.ReceiptInput(l[pmap["PCM500"].id], 2600, "PCM2409", t + dt.timedelta(days=540)),
        purchasing.ReceiptInput(l[pmap["AMX500"].id], 1500, "AMX2405", t + dt.timedelta(days=400)),
        purchasing.ReceiptInput(l[pmap["CTZ10"].id], 1500, "CTZ2402", t + dt.timedelta(days=75)),
    ])
    po2 = purchasing.save_purchase_order(session, admin, supplier_id=sup2.id, warehouse_id=wh1.id, lines=[
        purchasing.POLineInput(pmap["MET500"].id, 2000, 6100),
        purchasing.POLineInput(pmap["AML5"].id, 1500, 4100),
        purchasing.POLineInput(pmap["ORS"].id, 800, 11000),
        purchasing.POLineInput(pmap["VITC"].id, 1000, 2500),
        purchasing.POLineInput(pmap["SAN500"].id, 600, 4800),
    ])
    purchasing.approve_purchase_order(session, admin, po2.id)
    l = {ln.product_id: ln.id for ln in po2.lines}
    purchasing.receive_purchase_order(session, admin, po2.id, [
        purchasing.ReceiptInput(l[pmap["MET500"].id], 2000, "MET2311", t + dt.timedelta(days=700)),
        purchasing.ReceiptInput(l[pmap["AML5"].id], 1200, "AML2404", t + dt.timedelta(days=300)),
        purchasing.ReceiptInput(l[pmap["ORS"].id], 800, "ORS2403", t + dt.timedelta(days=200)),
        purchasing.ReceiptInput(l[pmap["SAN500"].id], 600, "SAN2406", t + dt.timedelta(days=500)),
        purchasing.ReceiptInput(l[pmap["VITC"].id], 600, "VTC2407", t + dt.timedelta(days=330)),
    ])  # rest of VITC and AML outstanding -> partially received
    purchasing.save_purchase_order(session, admin, supplier_id=sup1.id, warehouse_id=wh["MDY"].id, lines=[
        purchasing.POLineInput(pmap["PCM500"].id, 200, 3200),
        purchasing.POLineInput(pmap["SAN500"].id, 50, 4800),
    ], expected_date=t + dt.timedelta(days=14))  # left as draft for the manager to approve

    # Spread stock across the other warehouses
    from .services import inventory
    for batch, dest, qty in [("PCM2409", wh2, 300), ("PCM2409", wh3, 200), ("MET2311", wh["MDY"], 250),
                             ("AMX2405", wh["ND-MIN2"], 150)]:
        lvl = next(r for r in inventory.list_stock(session, admin, search=batch)
                   if r.warehouse_id == wh1.id)
        inventory.transfer_stock(session, admin, lvl.stock_level_id, dest.id, qty, "Stock distribution")

    # A year of invoiced sales, spread over calendar months (1st to month end) up to today.
    # Each department's reps sell that department's products, to every customer, and every
    # rep has sales in the current month so the dashboard is full from day one.
    import random
    rng = random.Random(7)
    product_dept = {"PCM500": "EUC", "AMX500": "RICO", "MET500": "RICO", "AML5": "RICO",
                    "ORS": "EUC", "VITC": "EUC", "CTZ10": "EUC", "SAN500": "EUC"}
    reps = {"RICO": ["rico1", "rico2"], "EUC": ["euc1", "euc2"]}
    weight = {"rico1": 1.3, "rico2": 0.8, "euc1": 1.1, "euc2": 0.7}
    customers = list(cmap)
    reasons = ["Prompt / cash payment", "Bulk / volume order", "Contract price (hospital / tender)"]
    sales_plan = []
    for months_ago in range(11, -1, -1):
        y, m = divmod(t.year * 12 + t.month - 1 - months_ago, 12)
        first = dt.date(y, m + 1, 1)
        last = t if months_ago == 0 else (dt.date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1)
                                          - dt.timedelta(days=1))
        for sp in ("rico1", "rico2", "euc1", "euc2"):
            for _ in range(2 if months_ago == 0 else rng.randint(1, 3)):
                day = first + dt.timedelta(days=rng.randint(0, (last - first).days))
                sales_plan.append((day, sp, months_ago))
    sales_plan.sort()
    for n, (day, sp, months_ago) in enumerate(sales_plan):
        d = "RICO" if sp.startswith("rico") else "EUC"
        skus = [k for k, v in product_dept.items() if v == d]
        picks = rng.sample(skus, k=min(len(skus), rng.randint(1, 3)))
        extra = rng.random() < 0.15
        inv = invoicing.quick_invoice(
            session, staff[sp], department_id=dept[d].id, warehouse_id=wh1.id,
            customer_id=cmap[customers[n % len(customers)]].id, issue_date=day,
            lines=[sales.SOLineInput(pmap[k].id, max(1, int(rng.randint(5, 30) * weight[sp])),
                                     rng.choice([0, 0, 0, 5])) for k in picks],
            extra_discount_type="pct" if extra else "", extra_discount_value=2 if extra else 0,
            discount_reason=rng.choice(reasons) if extra else "")
        if months_ago >= 2 or rng.random() < 0.3:
            invoicing.record_payment(session, admin, inv.id, amount=inv.total,
                                     payment_date=min(t, day + dt.timedelta(days=20)),
                                     method="Bank transfer", reference=f"BANK-{inv.id:05d}")
        elif rng.random() < 0.5:
            invoicing.record_payment(session, admin, inv.id, amount=inv.total / 2,
                                     payment_date=t, method="Cash")

    # Orders in each workflow state
    def order(cust, lines, ref="", sp="euc1", d="EUC"):
        return sales.save_order(session, staff[sp], customer_id=cmap[cust].id, warehouse_id=wh1.id,
                                lines=[sales.SOLineInput(pmap[k].id, q, disc) for k, q, disc in lines],
                                customer_ref=ref, department_id=dept[d].id)

    o2 = order("C001", [("CTZ10", 20, 0), ("PCM500", 15, 0)], "PO-0458")
    sales.approve_order(session, staff["manager"], o2.id)
    sales.mark_picked(session, staff["warehouse"], o2.id)
    sales.dispatch(session, staff["warehouse"], o2.id)          # ready to invoice
    o3 = order("C003", [("AMX500", 30, 0), ("MET500", 5, 0)], sp="rico1", d="RICO")
    sales.approve_order(session, staff["manager"], o3.id)        # waiting to be picked
    order("C001", [("AMX500", 25, 0), ("MET500", 20, 2.5)], "PO-0461", sp="rico2", d="RICO")  # draft
    settings = get_settings(session)
    settings.default_tax_rate = Decimal(0)
    settings.training_mode = True
    session.flush()
