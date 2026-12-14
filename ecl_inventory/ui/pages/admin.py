"""Administration: users, company settings, audit log."""
from __future__ import annotations

import datetime as dt
import io

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from ...models import AuditLog, User
from ...security import Perm, Role
from ...services import users
from ...services.catalog import save_settings
from ...services.common import get_settings, require
from ..widgets import (
    Column,
    DataTable,
    Field,
    FormDialog,
    Page,
    date_edit,
    date_value,
    fmt_date,
    primary_button,
    run_service,
)

ROLE_OPTIONS = [(r.label, r) for r in Role]


class UsersPage(Page):
    title = "Users & Roles"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        add = primary_button("New user")
        edit = QPushButton("Edit")
        reset = QPushButton("Reset password...")
        unlock = QPushButton("Unlock")
        unlock.setToolTip("Unlock an account locked after 5 wrong passwords")
        add.clicked.connect(self._add)
        edit.clicked.connect(lambda: self._edit(self.table.selected_id()))
        reset.clicked.connect(self._reset)
        unlock.clicked.connect(self._unlock)
        self.toolbar(add, edit, reset, unlock)
        self.table = DataTable([Column("Username"), Column("Full name", stretch=True), Column("Email"),
                                Column("Role"), Column("Department"), Column("Status"),
                                Column("Last login")])
        self.table.activated_id.connect(self._edit)
        self.layout_.addWidget(self.table)
        help_ = QLabel(
            "<b>Admin</b>: everything, including users and settings. "
            "<b>Manager</b>: approves orders and POs, sees costs and financial reports. "
            "<b>Sales</b>: customers, orders, invoices and payments; cannot change stock or prices. "
            "<b>Warehouse</b>: receives goods, adjusts/transfers stock, picks and dispatches; "
            "cannot see prices or invoices. "
            "<b>Department</b>: Sales staff see the orders and invoices of their own department "
            "and always sell for it. "
            "<b>Locked</b>: 5 wrong passwords in a row; select the user and click Unlock.")
        help_.setWordWrap(True)
        help_.setObjectName("Hint")
        self.layout_.addWidget(help_)

    def refresh(self):
        rows = run_service(self, lambda s: [
            (u.id, [u.username, u.full_name, u.email, Role(u.role).label,
                    u.department.name if u.department else "",
                    "Locked" if users.is_locked(u) else "Active" if u.active else "Disabled",
                    u.last_login_at or ""]) for u in users.list_users(s, self.ctx.user)])
        if rows is not None:
            self.table.set_rows(rows)

    def _departments(self):
        from ...services.sales import list_departments
        return [("(none)", None)] + (run_service(self, lambda s: [
            (d.name, d.id) for d in list_departments(s)]) or [])

    def _add(self):
        fields = [Field("username", "Username", required=True),
                  Field("full_name", "Full name", required=True), Field("email", "Email"),
                  Field("role", "Role", "combo", options=ROLE_OPTIONS),
                  Field("department_id", "Department", "combo", options=self._departments(),
                        hint="For Sales staff: the department they sell for."),
                  Field("password", "Temporary password", "password", required=True,
                        hint="At least 8 characters with letters and numbers. "
                             "The user must change it at first login.")]

        def submit(v):
            return run_service(self, lambda s: users.create_user(
                s, self.ctx.user, username=v["username"], full_name=v["full_name"], role=v["role"],
                password=v["password"], email=v["email"], department_id=v["department_id"]).id) is not None
        if FormDialog(self, "New user", fields, {"role": Role.SALES}, submit).exec():
            self.refresh()

    def _edit(self, uid):
        if not uid:
            return
        vals = run_service(self, lambda s: (lambda u: {"full_name": u.full_name, "email": u.email,
                                                       "role": Role(u.role), "active": u.active,
                                                       "username": u.username,
                                                       "department_id": u.department_id})(s.get(User, uid)))
        if not vals:
            return
        fields = [Field("username", "Username", readonly=True), Field("full_name", "Full name", required=True),
                  Field("email", "Email"), Field("role", "Role", "combo", options=ROLE_OPTIONS),
                  Field("department_id", "Department", "combo", options=self._departments(),
                        hint="For Sales staff: the department they sell for."),
                  Field("active", "Account enabled", "bool")]

        def submit(v):
            return run_service(self, lambda s: users.update_user(
                s, self.ctx.user, uid, full_name=v["full_name"], email=v["email"], role=v["role"],
                active=v["active"], department_id=v["department_id"]).id) is not None
        if FormDialog(self, "Edit user", fields, vals, submit).exec():
            self.refresh()

    def _reset(self):
        uid = self.table.selected_id()
        if not uid:
            return
        pw, ok = QInputDialog.getText(self, "Reset password",
                                      "New temporary password (user must change it at next login):",
                                      QLineEdit.Password)
        if ok and pw:
            run_service(self, users.reset_password, self.ctx.user, uid, pw, success="Password reset.")
            self.refresh()

    def _unlock(self):
        uid = self.table.selected_id()
        if uid and run_service(self, lambda s: users.unlock_user(s, self.ctx.user, uid).id,
                               success="Account unlocked."):
            self.refresh()


class SettingsPage(Page):
    title = "Company Settings"

    TEXT = [("company_name", "Company name"), ("phone", "Phone"), ("email", "Email"),
            ("website", "Website"), ("registration_no", "Company registration no."),
            ("tax_id", "Taxpayer ID (TIN)"), ("currency_code", "Currency code")]
    MULTI = [("address", "Address"),
             ("bank_details", "Bank details (printed on invoices)"),
             ("invoice_footer", "Invoice footer text")]
    INTS = [("payment_terms_days", "Default payment terms (days)", 0, 365),
            ("currency_decimals", "Currency decimal places", 0, 2),
            ("expiry_warning_days", "Expiry warning (days)", 0, 1095),
            ("min_shelf_life_days", "Minimum shelf life to sell (days)", 0, 1095),
            ("max_sales_discount_pct", "Most discount Sales staff can give (%)", 0, 100)]

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        scroll.setWidget(inner)
        self.layout_.addWidget(scroll)
        cols = QHBoxLayout(inner)
        left = QGroupBox("Company details (printed on invoices)")
        lf = QFormLayout(left)
        self.w: dict[str, QWidget] = {}
        for key, label in self.TEXT:
            self.w[key] = QLineEdit()
            lf.addRow(label, self.w[key])
        for key, label in self.MULTI:
            self.w[key] = QPlainTextEdit()
            self.w[key].setFixedHeight(92)
            lf.addRow(label, self.w[key])
        cols.addWidget(left, 3)

        right = QVBoxLayout()
        opts = QGroupBox("Invoicing && stock rules")
        of = QFormLayout(opts)
        for key, label, lo, hi in self.INTS:
            sp = QSpinBox()
            sp.setRange(lo, hi)
            self.w[key] = sp
            of.addRow(label, sp)
        self.w["default_tax_rate"] = QLineEdit()
        of.addRow("Default tax rate for new products (%)", self.w["default_tax_rate"])
        hint = QLabel("Minimum shelf life: batches expiring within this many days are not "
                      "allocated to customer orders.\nDiscount limit: the most Sales staff can take off "
                      "an order or invoice in total (line and extra discounts together). Managers and "
                      "Admins have no limit; 100 means no limit.")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        of.addRow(hint)
        right.addWidget(opts)

        self.images: dict[str, bytes | None] = {"logo_png": None, "mmqr_png": None}
        self.previews: dict[str, QLabel] = {}
        for key, title, empty in [
                ("logo_png", "Logo", "No logo uploaded.\nInvoices show the company name only."),
                ("mmqr_png", "MMQR payment code",
                 "No MMQR uploaded.\nUpload the company's MMQR image (from the bank or the\n"
                 "KBZPay / AYA Pay / CB Pay merchant app) to print it on every invoice\n"
                 "with the amount due, so customers can scan to pay.")]:
            box = QGroupBox(title)
            lv = QVBoxLayout(box)
            prev = QLabel()
            prev.setAlignment(Qt.AlignCenter)
            prev.setMinimumHeight(150)
            prev.setProperty("empty_text", empty)
            prev.setWordWrap(True)
            self.previews[key] = prev
            lv.addWidget(prev)
            lb = QHBoxLayout()
            up = QPushButton(f"Upload {title.split()[0]}...")
            rm = QPushButton("Remove")
            up.clicked.connect(lambda _c=False, k=key: self._upload(k))
            rm.clicked.connect(lambda _c=False, k=key: self._remove(k))
            lb.addWidget(up)
            lb.addWidget(rm)
            lv.addLayout(lb)
            right.addWidget(box)
        right.addStretch(1)
        cols.addLayout(right, 2)

        bar = QHBoxLayout()
        export = QPushButton("Export all data to Excel...")
        export.setToolTip("One Excel workbook with a sheet for each kind of data (Admin only).")
        export.clicked.connect(lambda: ExportDialog(self.ctx, self).exec())
        bar.addWidget(export)
        bar.addStretch(1)
        save = primary_button("Save settings")
        save.clicked.connect(self._save)
        bar.addWidget(save)
        self.layout_.addLayout(bar)

    def refresh(self):
        def load(s):
            require(self.ctx.user, Perm.MANAGE_SETTINGS)
            st = get_settings(s)
            return {k: getattr(st, k) for k in
                    [k for k, _ in self.TEXT] + [k for k, _ in self.MULTI] + [k for k, *_ in self.INTS]
                    + ["default_tax_rate", "logo_png", "mmqr_png"]}
        vals = run_service(self, load)
        if vals is None:
            return
        for k, w in self.w.items():
            v = vals.get(k)
            if isinstance(w, QSpinBox):
                w.setValue(int(v or 0))
            elif isinstance(w, QPlainTextEdit):
                w.setPlainText(v or "")
            else:
                w.setText("" if v is None else str(v))
        for key in self.images:
            self.images[key] = vals[key]
            self._show(key)

    def _show(self, key: str):
        prev, data = self.previews[key], self.images[key]
        if data:
            pm = QPixmap()
            pm.loadFromData(QByteArray(data))
            prev.setPixmap(pm.scaledToHeight(140, Qt.SmoothTransformation))
        else:
            prev.setPixmap(QPixmap())
            prev.setText(prev.property("empty_text"))

    def _upload(self, key: str):
        path, _ = QFileDialog.getOpenFileName(self, "Choose image", "", "Images (*.png *.jpg *.jpeg)")
        if not path:
            return
        from PIL import Image
        try:
            img = Image.open(path)
            img.thumbnail((1200, 1200))
            buf = io.BytesIO()
            img.save(buf, "PNG")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Image", f"Could not read image: {exc}")
            return
        self.images[key] = buf.getvalue()
        self._show(key)

    def _remove(self, key: str):
        self.images[key] = None
        self._show(key)

    def _save(self):
        data = {}
        for k, w in self.w.items():
            if isinstance(w, QSpinBox):
                data[k] = w.value()
            elif isinstance(w, QPlainTextEdit):
                data[k] = w.toPlainText()
            else:
                data[k] = w.text()
        data.update(self.images)
        if run_service(self, save_settings, self.ctx.user, data, success="Settings saved.") is not None:
            self.ctx.reload_settings()


class AuditLogPage(Page):
    title = "Audit Log"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.search = self.search_box("Filter by user, action, record or details...")
        self.entity = QComboBox()
        self.entity.addItem("All records", None)
        for e in ["sales_order", "purchase_order", "supplier_return", "invoice", "stock", "product",
                  "customer", "supplier", "warehouse", "user", "settings"]:
            self.entity.addItem(e.replace("_", " ").title(), e)
        self.entity.currentIndexChanged.connect(lambda _i: self.refresh())
        export = QPushButton("Export CSV")
        export.clicked.connect(lambda: self.table.export_csv(self, "audit_log.csv"))
        self.toolbar(self.search, self.entity, export)
        self.table = DataTable([Column("When"), Column("User"), Column("Action"), Column("Record"),
                                Column("Details", stretch=True)])
        self.layout_.addWidget(self.table)

    def refresh(self):
        text = self.search.text().strip().lower()

        def load(s):
            require(self.ctx.user, Perm.VIEW_AUDIT_LOG)
            q = (select(AuditLog).options(joinedload(AuditLog.user))
                 .order_by(AuditLog.id.desc()).limit(2000))
            if self.entity.currentData():
                q = q.where(AuditLog.entity == self.entity.currentData())
            out = []
            for a in s.scalars(q):
                user = a.user.full_name if a.user else "system"
                rec = a.entity.replace("_", " ") + (f" #{a.entity_id}" if a.entity_id else "")
                if text and text not in f"{user} {a.action} {rec} {a.details}".lower():
                    continue
                out.append((a.id, [(fmt_date(a.timestamp), a.timestamp.isoformat()), user,
                                   a.action, rec, a.details]))
            return out
        rows = run_service(self, load)
        if rows is not None:
            self.table.set_rows(rows)


class ExportDialog(QDialog):
    """Admin: save every record to one Excel workbook, for all time or a date range."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Export all data to Excel")
        self.setMinimumWidth(440)
        form = QFormLayout(self)
        intro = QLabel("Saves one Excel workbook with a sheet for each kind of data: products, "
                       "customers, suppliers, stock, orders and invoices with their lines, "
                       "payments, purchase orders, supplier returns, stock movements and the "
                       "audit log. Names are shown instead of ID numbers.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.period = QComboBox()
        self.period.addItem("All time", "all")
        self.period.addItem("A date range", "range")
        form.addRow("Period", self.period)
        today = dt.date.today()
        self.start = date_edit(dt.date(today.year, 1, 1))
        self.end = date_edit(today)
        form.addRow("From", self.start)
        form.addRow("To", self.end)
        note = QLabel("The date range only limits orders, invoices, payments, purchase orders, "
                      "returns, stock movements and the audit log. Products, customers, "
                      "suppliers, users and stock are always complete.")
        note.setWordWrap(True)
        note.setObjectName("Hint")
        form.addRow(note)
        self.period.currentIndexChanged.connect(self._toggle)
        self._toggle()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Export...")
        bb.accepted.connect(self._go)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _toggle(self):
        on = self.period.currentData() == "range"
        self.start.setEnabled(on)
        self.end.setEnabled(on)

    def _go(self):
        from ...services.export import export_all
        rng = self.period.currentData() == "range"
        start, end = (date_value(self.start), date_value(self.end)) if rng else (None, None)
        if rng and end < start:
            start, end = end, start
        name = f"EOS-data-{dt.date.today():%Y-%m-%d}" + (f"-{start:%Y%m%d}-{end:%Y%m%d}" if rng else "-all")
        path, _ = QFileDialog.getSaveFileName(self, "Save Excel workbook", name + ".xlsx",
                                              "Excel workbook (*.xlsx)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            counts = run_service(self, lambda s: export_all(s, self.ctx.user, path, start, end))
        finally:
            QApplication.restoreOverrideCursor()
        if counts is None:
            return
        QMessageBox.information(self, "Export finished",
                                f"Saved {sum(counts.values()):,} rows on {len(counts)} sheets to:\n{path}")
        self.accept()
