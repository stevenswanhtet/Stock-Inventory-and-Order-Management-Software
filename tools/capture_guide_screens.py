"""Capture the screenshots used in the user guide, from a fresh trial (sample data) database.

    QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=2 python tools/capture_guide_screens.py <out_dir>
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "guide-images")
OUT.mkdir(parents=True, exist_ok=True)
DB = Path(tempfile.mkdtemp()) / "guide.db"
os.environ["ECL_DATABASE_URL"] = f"sqlite:///{DB}"

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

app = QApplication(sys.argv)
NEXT: list = [None]


def _capture_exec(self):
    """Instead of waiting for a click, show the dialog, photograph it and close it."""
    self.show()
    app.processEvents()
    app.processEvents()
    if NEXT[0]:
        self.grab().save(str(OUT / f"{NEXT[0]}.png"))
        NEXT[0] = None
    self.close()
    return 0


QDialog.exec = _capture_exec
QMessageBox.question = lambda *a, **k: QMessageBox.No

from ecl_inventory import db, seed  # noqa: E402
from ecl_inventory.services import users  # noqa: E402
from ecl_inventory.ui import login as L  # noqa: E402
from ecl_inventory.ui.dashboard_app import DashboardWindow  # noqa: E402
from ecl_inventory.ui.main_window import MainWindow  # noqa: E402
from ecl_inventory.ui.pages.sales import SalesOrderDialog  # noqa: E402
from ecl_inventory.ui.style import QSS  # noqa: E402
from ecl_inventory.ui.widgets import AppContext  # noqa: E402

app.setStyle("Fusion")
app.setStyleSheet(QSS)
db.init_engine()
db.create_schema()
with db.session_scope() as s:
    seed.load_demo_data(s, seed.bootstrap(s, "admin", "test1234"))


def dialog(name, fn):
    NEXT[0] = name
    fn()


def shot(w, name):
    app.processEvents()
    w.grab().save(str(OUT / f"{name}.png"))


lg = L.LoginDialog()
lg.show()
shot(lg, "signin")
conn = L.ConnectionDialog()
conn.kind.setCurrentIndex(conn.kind.findData("pg"))     # show the shared-server fields
dialog("connection", conn.exec)
dialog("firstrun", lambda: L.FirstRunDialog().exec())

with db.session_scope() as s:
    admin = users.authenticate(s, "admin", "test1234")
ctx = AppContext(admin)
ctx.reload_settings()
w = MainWindow(ctx)
w.resize(1360, 820)
w.show()
P = {p.title: p for p in w.pages}


def go(title):
    w.navigate(title)
    app.processEvents()


go("Customer Orders")
shot(w, "main")
go("Company Settings")
shot(w, "settings")
go("Warehouses")
shot(w, "warehouses")
dialog("warehouse_form", lambda: P["Warehouses"].open_editor(None))
go("Departments")
shot(w, "departments")
with db.session_scope() as s:                    # show one locked account in the list
    from ecl_inventory.models import User
    locked = s.query(User).filter_by(username="euc2").one()
    locked.failed_logins, locked.locked_until = 5, locked.created_at
go("Users & Roles")
shot(w, "users")
dialog("user_form", P["Users & Roles"]._add)
go("Products")
shot(w, "products")
dialog("product_form", lambda: P["Products"].open_editor(None))
go("Suppliers")
dialog("supplier_form", lambda: P["Suppliers"].open_editor(None))
go("Customers")
shot(w, "customers")
dialog("customer_form", lambda: P["Customers"].open_editor(None))
go("Stock")
shot(w, "stock")
dialog("opening_stock", P["Stock"].opening)
P["Stock"].table.selectRow(0)
dialog("hold", P["Stock"].hold)
go("Purchase Orders")
shot(w, "purchase_orders")
dialog("po_form", lambda: P["Purchase Orders"]._edit(None))
with db.session_scope() as s:
    from sqlalchemy import select
    from ecl_inventory.models import PurchaseOrder
    partial_po = s.scalar(select(PurchaseOrder.id).where(PurchaseOrder.status == "PARTIALLY RECEIVED"))
P["Purchase Orders"].table.select_id(partial_po)              # partly received PO
dialog("receive", P["Purchase Orders"]._receive)
with db.session_scope() as s:
    received_po = s.scalar(select(PurchaseOrder.id).where(PurchaseOrder.status == "RECEIVED")
                           .order_by(PurchaseOrder.id.desc()))
from ecl_inventory.ui.pages.supplier_returns import SupplierReturnDialog  # noqa: E402
dialog("return_form", lambda: SupplierReturnDialog(P["Purchase Orders"], received_po).exec())
go("Supplier Returns")
shot(w, "supplier_returns")
dialog("return_summary", P["Supplier Returns"]._summary)
go("Customer Orders")
shot(w, "orders")
with db.session_scope() as s:
    from sqlalchemy import func, select
    from ecl_inventory.models import SalesOrder
    last_order = s.scalar(select(func.max(SalesOrder.id)))      # the sample draft order
    first_invoiced = s.scalar(select(func.min(SalesOrder.id)))
    dispatched = s.scalar(select(SalesOrder.id).where(SalesOrder.status == "DISPATCHED"))
    approved = s.scalar(select(SalesOrder.id).where(SalesOrder.status == "APPROVED"))
draft = SalesOrderDialog(P["Customer Orders"], last_order)
draft.show()
shot(draft, "order_form")
draft.close()
with db.session_scope() as s:                    # a file on the approved order, for the view
    from ecl_inventory.services import sales as sales_svc
    sales_svc.add_attachment(s, admin, approved, "Customer PO 4471.pdf", b"%PDF-1.4 sample" * 900)
dialog("picklist", lambda: P["Customer Orders"]._view(approved))
from ecl_inventory.ui.pages.sales import BatchPickDialog  # noqa: E402
with db.session_scope() as s:
    approved_line = max(s.get(SalesOrder, approved).lines, key=lambda line: len(line.allocations)).id
dialog("batchpick", lambda: BatchPickDialog(P["Customer Orders"], ctx, approved_line).exec())
P["Customer Orders"].table.select_id(first_invoiced)
dialog("order_invoice", P["Customer Orders"]._invoice)
P["Customer Orders"].table.select_id(dispatched)
dialog("create_invoice", P["Customer Orders"]._invoice)
w._fold("Records", True)
w._fold("Administration", True)
app.processEvents()
w.side.grab().save(str(OUT / "sidebar_folded.png"))
w._fold("Records", False)
w._fold("Administration", False)
go("Invoices")
shot(w, "invoices")
q = SalesOrderDialog(P["Invoices"], None, quick=True)
q.show()
q.department.setCurrentIndex(q.department.findText("Eucalyptus"))
q.customer.setCurrentIndex(1)
q.lines.table.removeRow(0)
for pid, n in zip(list(q.products)[:2], (12, 5)):
    r = q.lines.add_row({"Product": pid, "Quantity": n, "Unit price": q.products[pid].price})
    q._fill_info(r, pid)
q.lines.recalc_all()
q.discount.kind.setCurrentIndex(1)
q.discount.value.setValue(2)
q.discount.reason.setCurrentText("Prompt / cash payment")
shot(q, "new_invoice")
q.close()
P["Invoices"].table.selectRow(0)
dialog("payment", lambda: P["Invoices"]._pay(P["Invoices"].table.selected_id()))
from ecl_inventory.ui.pages.invoices import InvoiceView  # noqa: E402
dialog("invoice_view", lambda: InvoiceView(P["Invoices"], ctx, P["Invoices"].table.selected_id()).exec())
with db.session_scope() as s:                    # a cancelled invoice, for the manual
    from ecl_inventory.models import Invoice
    from ecl_inventory.services import invoicing
    unpaid = s.scalar(select(Invoice.id).where(Invoice.amount_paid == 0).order_by(Invoice.id.desc()))
    invoicing.cancel_invoice(s, admin, unpaid, "Entered for the wrong customer")
dialog("invoice_cancelled", lambda: InvoiceView(P["Invoices"], ctx, unpaid).exec())
with db.session_scope() as s:                    # an invoice with payments on it
    part_paid = s.scalar(select(Invoice.id)
                         .where(Invoice.amount_paid > 0, Invoice.amount_paid < Invoice.total)
                         .order_by(Invoice.id.desc()))
P["Invoices"].refresh()
P["Invoices"].table.select_id(part_paid)
dialog("payments_list", lambda: P["Invoices"]._payments(part_paid))
go("Reports")
P["Reports"].tabs.setCurrentIndex(3)
shot(w, "reports")
w.timer.stop()
w.close()

ds = L.LoginDialog(dashboard=True)
ds.show()
shot(ds, "dash_signin")
with db.session_scope() as s:
    mgr = users.authenticate(s, "manager", seed.DEMO_PASSWORD)
mctx = AppContext(mgr)
mctx.reload_settings()
db.set_read_only()
dw = DashboardWindow(mctx)
dw.resize(1400, 880)
dw.show()
dw.period.setCurrentIndex(dw.period.findData("last_12"))
shot(dw, "dash_app")
dw.drill("salesperson", None)
shot(dw, "dash_people")
top_product = dw.overview._ids["products"][0]
dw.drill("product", top_product)
shot(dw, "dash_product")
dw.drill("warehouse", None)
shot(dw, "dash_warehouse")
dw.timer.stop()
print(f"Saved {len(list(OUT.glob('*.png')))} screenshots to {OUT}")
