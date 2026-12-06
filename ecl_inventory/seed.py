"""First-run setup and optional demo data."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy.orm import Session

from .security import CurrentUser, Role
from .services import catalog, invoicing, purchasing, sales, users
from .services.common import get_settings, today

PLACEHOLDER_SETTINGS = {
    "company_name": "Eucalyptus Co.Ltd",
    "address": "No. [000], [Street Name], [Township]\nYangon, Myanmar",
    "phone": "+95 [0 0000 0000]",
    "email": "accounts@[company-domain].com",
    "website": "",
    "registration_no": "[Company Registration No.]",
    "tax_id": "[Taxpayer ID]",
    "bank_details": "Bank: [Bank Name]\nAccount name: Eucalyptus Co.Ltd\n"
                    "Account no.: [0000 0000 0000]\nBranch: [Branch]",
    "invoice_footer": "Thank you for your business. Goods remain the property of Eucalyptus Co.Ltd "
                      "until paid in full.",
}


def bootstrap(session: Session, admin_username: str, admin_password: str,
              admin_full_name: str = "System Administrator") -> CurrentUser:
    """Create the company settings row and the first Admin account."""
    settings = get_settings(session)
    for k, v in PLACEHOLDER_SETTINGS.items():
        if not getattr(settings, k):
            setattr(settings, k, v)
    if users.user_count(session):
        raise RuntimeError("Users already exist; bootstrap is only for an empty database.")
    admin = users.create_user(session, None, username=admin_username, full_name=admin_full_name,
                              role=Role.ADMIN, password=admin_password, must_change_password=False)
    session.flush()
    return users.to_current(admin)


DEMO_PASSWORD = "Demo12345"


def load_demo_data(session: Session, admin: CurrentUser) -> None:
    """Realistic sample data so every screen has something to show."""
    for uname, full, role in [("manager", "Daw Thandar (Manager)", Role.MANAGER),
                              ("sales", "Ko Aung (Sales)", Role.SALES),
                              ("warehouse", "U Min (Warehouse)", Role.WAREHOUSE)]:
        users.create_user(session, admin, username=uname, full_name=full, role=role,
                          password=DEMO_PASSWORD, must_change_password=False)

    # Three warehouses, all in North Dagon; WH1 is the official (registered) warehouse.
    wh1 = catalog.save_warehouse(session, admin, {
        "code": "WH1", "name": "Official Warehouse", "is_official": True,
        "address": "[Address], North Dagon Township\nYangon"})
    wh2 = catalog.save_warehouse(session, admin, {
        "code": "WH2", "name": "Warehouse 2",
        "address": "[Address], North Dagon Township\nYangon"})
    wh3 = catalog.save_warehouse(session, admin, {
        "code": "WH3", "name": "Warehouse 3",
        "address": "[Address], North Dagon Township\nYangon"})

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
    ]
    cmap = {}
    for code, name, ctype, contact, phone, addr, terms in custs:
        cmap[code] = catalog.save_customer(session, admin, {
            "code": code, "name": name, "customer_type": ctype, "contact_person": contact,
            "phone": phone, "billing_address": addr, "payment_terms_days": terms,
            "email": f"accounts@{code.lower()}.example",
        })

    t = today()
    # Purchase orders -> received stock with batches/expiry
    po1 = purchasing.save_purchase_order(session, admin, supplier_id=sup1.id, warehouse_id=wh1.id, lines=[
        purchasing.POLineInput(pmap["PCM500"].id, 400, 3200),
        purchasing.POLineInput(pmap["AMX500"].id, 200, 9000),
        purchasing.POLineInput(pmap["CTZ10"].id, 150, 3600),
    ], supplier_ref="GPL-INV-7781")
    purchasing.approve_purchase_order(session, admin, po1.id)
    l = {ln.product_id: ln.id for ln in po1.lines}
    purchasing.receive_purchase_order(session, admin, po1.id, [
        purchasing.ReceiptInput(l[pmap["PCM500"].id], 150, "PCM2401", t + dt.timedelta(days=60)),
        purchasing.ReceiptInput(l[pmap["PCM500"].id], 250, "PCM2409", t + dt.timedelta(days=540)),
        purchasing.ReceiptInput(l[pmap["AMX500"].id], 200, "AMX2405", t + dt.timedelta(days=400)),
        purchasing.ReceiptInput(l[pmap["CTZ10"].id], 150, "CTZ2402", t + dt.timedelta(days=75)),
    ])

    po2 = purchasing.save_purchase_order(session, admin, supplier_id=sup2.id, warehouse_id=wh1.id, lines=[
        purchasing.POLineInput(pmap["MET500"].id, 300, 6100),
        purchasing.POLineInput(pmap["AML5"].id, 200, 4100),
        purchasing.POLineInput(pmap["ORS"].id, 80, 11000),
        purchasing.POLineInput(pmap["VITC"].id, 100, 2500),
    ])
    purchasing.approve_purchase_order(session, admin, po2.id)
    l = {ln.product_id: ln.id for ln in po2.lines}
    purchasing.receive_purchase_order(session, admin, po2.id, [
        purchasing.ReceiptInput(l[pmap["MET500"].id], 300, "MET2311", t + dt.timedelta(days=700)),
        purchasing.ReceiptInput(l[pmap["AML5"].id], 120, "AML2404", t + dt.timedelta(days=300)),
        purchasing.ReceiptInput(l[pmap["ORS"].id], 80, "ORS2403", t + dt.timedelta(days=200)),
    ])  # VITC + rest of AML outstanding -> partially received

    purchasing.save_purchase_order(session, admin, supplier_id=sup1.id, warehouse_id=wh3.id, lines=[
        purchasing.POLineInput(pmap["PCM500"].id, 200, 3200),
        purchasing.POLineInput(pmap["SAN500"].id, 50, 4800),
    ], expected_date=t + dt.timedelta(days=14))  # left as draft for the manager to approve

    # Move some paracetamol to Warehouse 2
    from .services import inventory
    lvl = next(r for r in inventory.list_stock(session, admin, search="PCM2409"))
    inventory.transfer_stock(session, admin, lvl.stock_level_id, wh2.id, 60, "Move overflow stock to WH2")

    # Sales orders in each workflow state
    def order(cust, lines, ref=""):
        return sales.save_order(session, admin, customer_id=cmap[cust].id, warehouse_id=wh1.id,
                                lines=[sales.SOLineInput(pmap[s].id, q, d) for s, q, d in lines],
                                customer_ref=ref)

    o1 = order("C002", [("PCM500", 120, 0), ("AMX500", 40, 5), ("ORS", 10, 0)], "GLH-PO-1123")
    sales.approve_order(session, admin, o1.id)
    sales.mark_picked(session, admin, o1.id)
    sales.dispatch(session, admin, o1.id)
    inv1 = invoicing.create_invoice(session, admin, o1.id, issue_date=t - dt.timedelta(days=50))
    invoicing.record_payment(session, admin, inv1.id, amount=inv1.total / 2, method="Bank transfer",
                             reference="KBZ-55821", payment_date=t - dt.timedelta(days=20))

    o2 = order("C001", [("CTZ10", 20, 0), ("MET500", 15, 0), ("AML5", 10, 0)], "CCP-0458")
    sales.approve_order(session, admin, o2.id)
    sales.mark_picked(session, admin, o2.id)
    sales.dispatch(session, admin, o2.id)
    invoicing.create_invoice(session, admin, o2.id)

    o3 = order("C003", [("PCM500", 30, 0), ("ORS", 5, 0)])
    sales.approve_order(session, admin, o3.id)            # waiting to be picked
    order("C001", [("AMX500", 25, 0), ("MET500", 20, 2.5)], "CCP-0461")   # draft
    settings = get_settings(session)
    settings.default_tax_rate = Decimal(0)
    session.flush()
