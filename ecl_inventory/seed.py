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


DEMO_PASSWORD = "Demo12345"


def load_demo_data(session: Session, admin: CurrentUser) -> None:
    """Realistic sample data (a year of sales) so every screen and chart has content."""
    staff = {}
    for uname, full, role in [("manager", "Daw Thandar", Role.MANAGER),
                              ("sales", "Ko Aung", Role.SALES),
                              ("sales2", "Ma Hnin Wai", Role.SALES),
                              ("sales3", "Ko Zaw Min", Role.SALES),
                              ("warehouse", "U Min", Role.WAREHOUSE)]:
        staff[uname] = users.to_current(users.create_user(
            session, admin, username=uname, full_name=full, role=role, password=DEMO_PASSWORD,
            must_change_password=False))
    from .models import Department, Warehouse
    from sqlalchemy import select
    wh = {w.code: w for w in session.scalars(select(Warehouse))}
    dept = {d.code: d for d in session.scalars(select(Department))}
    wh1, wh2, wh3 = wh["ND-MAIN"], wh["ND-MIN1"], wh["PTN"]

    products = [
        ("PCM500", "Paracetamol", "Paracetamol", "500 mg", "Tablet", "10 x 10 tablets", "Analgesic", "Generic Pharma Ltd", 4500, 3200, 0, 100),
        ("AMX500", "Amoxicillin", "Amoxicillin trihydrate", "500 mg", "Capsule", "10 x 10 capsules", "Antibiotic", "Generic Pharma Ltd", 12500, 9000, 0, 50),
        ("MET500", "Metformin", "Metformin HCl", "500 mg", "Tablet", "10 x 10 tablets", "Antidiabetic", "Asia Generics", 8800, 6100, 0, 60),
        ("AML5", "Amlodipine", "Amlodipine besylate", "5 mg", "Tablet", "3 x 10 tablets", "Cardiovascular", "Asia Generics", 6200, 4100, 0, 40),
        ("ORS", "Oral Rehydration Salts", "ORS", "20.5 g", "Sachet", "Box of 50 sachets", "Rehydration", "Regional Labs", 15000, 11000, 0, 30),
        ("VITC", "Vitamin C", "Ascorbic acid", "1000 mg", "Effervescent", "Tube of 20", "Supplement", "Regional Labs", 3800, 2500, 5, 80),
        ("CTZ10", "Cetirizine", "Cetirizine HCl", "10 mg", "Tablet", "10 x 10 tablets", "Antihistamine", "Generic Pharma Ltd", 5200, 3600, 0, 50),
        ("SAN500", "Hand Sanitiser", "Ethanol 70%", "500 ml", "Gel", "Bottle", "Consumable", "CleanCare", 7000, 4800, 5, 20),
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

    sup1 = catalog.save_supplier(session, admin, {"code": "GPL", "name": "Generic Pharma Ltd",
                                                  "contact_person": "Mr. Rajesh", "phone": "+91 22 0000 0000",
                                                  "email": "orders@genericpharma.example", "address": "Mumbai, India"})
    sup2 = catalog.save_supplier(session, admin, {"code": "AGX", "name": "Asia Generics Co.",
                                                  "contact_person": "Ms. Lee", "phone": "+66 2 000 0000",
                                                  "email": "sales@asiagenerics.example", "address": "Bangkok, Thailand"})

    custs = [
        ("C001", "City Care Pharmacy", "Pharmacy", "Daw Hla", "+95 9 111 111 111", "No. 12, Bogyoke Road\nKyauktada Township, Yangon", 30),
        ("C002", "Golden Lotus Hospital", "Hospital", "Dr. Kyaw", "+95 9 222 222 222", "No. 45, Pyay Road\nKamaryut Township, Yangon", 45),
        ("C003", "Shwe Clinic", "Clinic", "U Tun", "+95 9 333 333 333", "No. 7, 78th Street\nChanayethazan, Mandalay", 14),
        ("C004", "Ayeyar Health Pharmacy", "Pharmacy", "Daw Mya", "+95 9 444 444 444", "No. 21, Strand Road\nPathein", 30),
        ("C005", "Mandalay General Clinic", "Clinic", "Dr. Soe", "+95 9 555 555 555", "No. 3, 35th Street\nMandalay", 30),
        ("C006", "North Dagon Medical Centre", "Hospital", "Dr. Nwe", "+95 9 666 666 666", "No. 88, Pinlon Road\nNorth Dagon, Yangon", 45),
    ]
    cmap = {}
    for code, name, ctype, contact, phone, addr, terms in custs:
        cmap[code] = catalog.save_customer(session, admin, {
            "code": code, "name": name, "customer_type": ctype, "contact_person": contact,
            "phone": phone, "billing_address": addr, "payment_terms_days": terms,
            "email": f"accounts@{code.lower()}.example",
        })

    t = today()
    # Purchase orders -> received stock with batches/expiry (enough for a year of sales)
    po1 = purchasing.save_purchase_order(session, admin, supplier_id=sup1.id, warehouse_id=wh1.id, lines=[
        purchasing.POLineInput(pmap["PCM500"].id, 3000, 3200),
        purchasing.POLineInput(pmap["AMX500"].id, 1500, 9000),
        purchasing.POLineInput(pmap["CTZ10"].id, 1500, 3600),
    ], supplier_ref="GPL-INV-7781")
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

    # A year of invoiced sales by three salespeople across both departments
    import random
    rng = random.Random(7)
    product_dept = {"PCM500": "EUC", "AMX500": "RICO", "MET500": "RICO", "AML5": "RICO",
                    "ORS": "EUC", "VITC": "EUC", "CTZ10": "EUC", "SAN500": "EUC"}
    weight = {"sales": 1.3, "sales2": 1.0, "sales3": 0.7}
    for months_ago in range(11, -1, -1):
        for _ in range(4):
            sp = rng.choice(list(weight))
            d = rng.choice(["RICO", "EUC"])
            skus = [k for k, v in product_dept.items() if v == d]
            picks = rng.sample(skus, k=min(len(skus), rng.randint(1, 3)))
            day = t - dt.timedelta(days=months_ago * 30 + rng.randint(0, 25))
            if day > t:
                day = t
            inv = invoicing.quick_invoice(
                session, staff[sp], department_id=dept[d].id, warehouse_id=wh1.id,
                customer_id=cmap[rng.choice(list(cmap))].id, issue_date=day,
                lines=[sales.SOLineInput(pmap[k].id, max(1, int(rng.randint(5, 30) * weight[sp])),
                                         rng.choice([0, 0, 0, 5])) for k in picks])
            if months_ago >= 2 or rng.random() < 0.3:
                invoicing.record_payment(session, admin, inv.id, amount=inv.total,
                                         payment_date=min(t, day + dt.timedelta(days=20)),
                                         method="Bank transfer", reference=f"BANK-{inv.id:05d}")
            elif rng.random() < 0.5:
                invoicing.record_payment(session, admin, inv.id, amount=inv.total / 2,
                                         payment_date=t, method="Cash")

    # Orders in each workflow state
    def order(cust, lines, ref="", sp="sales", d="EUC"):
        return sales.save_order(session, staff[sp], customer_id=cmap[cust].id, warehouse_id=wh1.id,
                                lines=[sales.SOLineInput(pmap[k].id, q, disc) for k, q, disc in lines],
                                customer_ref=ref, department_id=dept[d].id)

    o2 = order("C001", [("CTZ10", 20, 0), ("PCM500", 15, 0)], "CCP-0458")
    sales.approve_order(session, staff["manager"], o2.id)
    sales.mark_picked(session, staff["warehouse"], o2.id)
    sales.dispatch(session, staff["warehouse"], o2.id)          # ready to invoice
    o3 = order("C003", [("AMX500", 30, 0), ("MET500", 5, 0)], sp="sales2", d="RICO")
    sales.approve_order(session, staff["manager"], o3.id)        # waiting to be picked
    order("C001", [("AMX500", 25, 0), ("MET500", 20, 2.5)], "CCP-0461", sp="sales3", d="RICO")  # draft
    settings = get_settings(session)
    settings.default_tax_rate = Decimal(0)
    session.flush()
