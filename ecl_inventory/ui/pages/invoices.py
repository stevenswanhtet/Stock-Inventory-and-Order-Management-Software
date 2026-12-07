"""Invoices: PDF, payments and status tracking."""
from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QVBoxLayout)

from ...invoice_pdf import invoice_pdf_bytes
from ...models import Invoice
from ...security import Perm
from ...services import invoicing
from ...services.common import get_settings, today
from ..widgets import (Column, DataTable, Page, confirm, date_edit, date_value, fmt_date, fmt_rate,
                       primary_button, run_service)
from .sales import SalesOrderDialog, sales_filters


def _render(s, invoice_id: int, copy_label: str = "", language: str | None = None) -> tuple[str, bytes]:
    """PDF bytes. ``language`` None means the customer's usual invoice language."""
    inv = s.get(Invoice, invoice_id)
    lang = language or (inv.customer.invoice_language if inv.customer else None) or "en"
    return inv.number, invoice_pdf_bytes(inv, get_settings(s), copy_label, lang)


def language_box() -> QComboBox:
    """'Print in' choice: the customer's usual language, English or Burmese."""
    box = QComboBox()
    box.addItem("Print in: customer's language", None)
    box.addItem("Print in: English", "en")
    box.addItem("Print in: Burmese (မြန်မာ)", "my")
    box.setToolTip("Language of the invoice PDF. Each customer's usual language is set on the "
                   "customer record.")
    return box


def open_invoice_pdf(parent, ctx, invoice_id: int, language: str | None = None) -> None:
    res = run_service(parent, lambda s: (invoicing.get_invoice(s, ctx.user, invoice_id),
                                         _render(s, invoice_id, language=language))[1])
    if not res:
        return
    number, pdf = res
    out = Path(tempfile.gettempdir()) / "EucalyptusInvoices"
    out.mkdir(exist_ok=True)
    path = out / f"{number}.pdf"
    try:
        path.write_bytes(pdf)
    except PermissionError:                 # the same invoice is still open in a PDF viewer
        path = out / f"{number}-{uuid.uuid4().hex[:6]}.pdf"
        path.write_bytes(pdf)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def save_invoice_pdf(parent, ctx, invoice_id: int, language: str | None = None) -> None:
    res = run_service(parent, lambda s: (invoicing.get_invoice(s, ctx.user, invoice_id),
                                         _render(s, invoice_id, language=language))[1])
    if not res:
        return
    number, pdf = res
    path, _ = QFileDialog.getSaveFileName(parent, "Save invoice PDF", f"{number}.pdf", "PDF files (*.pdf)")
    if path:
        Path(path).write_bytes(pdf)


class InvoiceView(QDialog):
    """An invoice on screen: header, lines, discounts and totals, with PDF and payment buttons."""

    def __init__(self, parent, ctx, invoice_id: int):
        super().__init__(parent)
        self.ctx, self.invoice_id = ctx, invoice_id
        m = ctx.money

        def load(s):
            inv = invoicing.get_invoice(s, ctx.user, invoice_id)
            st = inv.status_on(today())
            reason = f" ({inv.discount_reason})" if inv.discount_reason else ""
            line_disc = inv.discount_total - inv.extra_discount
            head = (f"<h3>{inv.number} <span style='color:#5F6B66'>({st.title()})</span></h3>"
                    f"<b>Bill to:</b> {inv.bill_to_name} &nbsp; <b>Order:</b> {inv.order.number}"
                    f" &nbsp; <b>Customer ref:</b> {inv.customer_ref or '-'}<br>"
                    f"<b>Date:</b> {fmt_date(inv.issue_date)} &nbsp; <b>Due:</b> {fmt_date(inv.due_date)}"
                    f" &nbsp; <b>Salesperson:</b> {inv.salesperson.full_name if inv.salesperson else '-'}"
                    + (f"<br><b>Notes:</b> {inv.notes}" if inv.notes else ""))
            rows = [(l.id, [l.position, l.description, l.batch_no, l.expiry_date, l.quantity,
                            (m(l.unit_price), l.unit_price),
                            "FOC" if l.discount_pct >= 100 else fmt_rate(l.discount_pct) if l.discount_pct else "",
                            fmt_rate(l.tax_rate),
                            (m(l.net_amount + l.extra_discount), l.net_amount + l.extra_discount)])
                    for l in inv.lines]
            tot = [("Subtotal", inv.subtotal)]
            if line_disc:
                tot.append(("Line discounts" + ("" if inv.extra_discount else reason), -line_disc))
            if inv.extra_discount:
                tot.append(("Invoice discount" + reason, -inv.extra_discount))
            tot += [("Tax", inv.tax_total), ("<b>Total</b>", inv.total), ("Paid", -inv.amount_paid),
                    ("<b>Balance due</b>", inv.balance)]
            return inv.number, head, rows, tot, st
        data = run_service(self, load)
        if data is None:
            return
        number, head, rows, tot, st = data
        self.setWindowTitle(f"Invoice {number}")
        self.resize(1180, 600)
        lay = QVBoxLayout(self)
        lab = QLabel(head)
        lab.setWordWrap(True)
        lay.addWidget(lab)
        cur = ctx.currency
        t = DataTable([Column("#", True), Column("Product", stretch=True), Column("Batch"), Column("Expiry"),
                       Column("Qty", True), Column("Unit price", True), Column("Disc %", True),
                       Column("Tax %", True), Column(f"Amount ({cur})", True)])
        t.set_rows(rows)
        lay.addWidget(t, 1)
        totals = QLabel("<table align='right' cellspacing='0' cellpadding='3'>" + "".join(
            f"<tr><td align='right'>{k}</td><td align='right' width='140'>{'<b>' if k.startswith('<b>') else ''}"
            f"{m(v)} {cur}</td></tr>" for k, v in tot) + "</table>")
        lay.addWidget(totals)
        bar = QHBoxLayout()
        self.language = language_box()
        pdf = QPushButton("Open PDF")
        pdf.clicked.connect(lambda: open_invoice_pdf(self, ctx, invoice_id, self.language.currentData()))
        save = QPushButton("Save PDF...")
        save.clicked.connect(lambda: save_invoice_pdf(self, ctx, invoice_id, self.language.currentData()))
        bar.addWidget(self.language)
        bar.addWidget(pdf)
        bar.addWidget(save)
        if ctx.can(Perm.RECORD_PAYMENTS) and st != "PAID":
            pay = QPushButton("Record payment...")

            def do_pay():
                dlg = PaymentDialog(self, ctx, invoice_id)
                if dlg.layout() is not None and dlg.exec():
                    ctx.data_changed()
                    self.accept()
            pay.clicked.connect(do_pay)
            bar.addWidget(pay)
        bar.addStretch(1)
        close = primary_button("Close")
        close.clicked.connect(self.accept)
        bar.addWidget(close)
        lay.addLayout(bar)


class PaymentDialog(QDialog):
    def __init__(self, parent, ctx, invoice_id: int):
        super().__init__(parent)
        self.ctx, self.invoice_id = ctx, invoice_id
        info = run_service(self, lambda s: (lambda i: (i.number, i.bill_to_name, i.total, i.balance))(
            s.get(Invoice, invoice_id)))
        if info is None:
            return
        number, customer, total, balance = info
        self.setWindowTitle(f"Record payment - {number}")
        form = QFormLayout(self)
        form.addRow("Customer", QLabel(f"<b>{customer}</b>"))
        form.addRow("Invoice total", QLabel(f"{ctx.money(total)} {ctx.currency}"))
        form.addRow("Balance due", QLabel(f"<b>{ctx.money(balance)} {ctx.currency}</b>"))
        self.amount = QDoubleSpinBox()
        self.amount.setDecimals(ctx.decimals)
        self.amount.setRange(0, float(balance))
        self.amount.setGroupSeparatorShown(True)
        self.amount.setValue(float(balance))
        self.date = date_edit(today())
        self.method = QComboBox()
        self.method.addItems(invoicing.PAYMENT_METHODS)
        self.ref = QLineEdit()
        self.ref.setPlaceholderText("Bank transaction ID, cheque no., receipt no.")
        self.note = QLineEdit()
        form.addRow("Amount received *", self.amount)
        form.addRow("Payment date", self.date)
        form.addRow("Method", self.method)
        form.addRow("Reference", self.ref)
        form.addRow("Note", self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _save(self):
        from decimal import Decimal
        amount = Decimal(str(round(self.amount.value(), self.ctx.decimals)))
        if run_service(self, invoicing.record_payment, self.ctx.user, self.invoice_id, amount=amount,
                       payment_date=date_value(self.date), method=self.method.currentText(),
                       reference=self.ref.text(), note=self.note.text()) is not None:
            self.accept()


class InvoicesPage(Page):
    title = "Invoices"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.search = self.search_box("Search invoice no., customer or reference...")
        self.status = QComboBox()
        self.status.addItem("All invoices", None)
        for st in invoicing.INVOICE_STATUSES:
            self.status.addItem(st.title(), st)
        self.status.currentIndexChanged.connect(lambda _i: self.refresh())
        self.new_btn = primary_button("New invoice...")
        self.new_btn.setToolTip("Fill in an invoice directly: stock is deducted and the invoice "
                                "issued in one step")
        self.new_btn.setVisible(ctx.can(Perm.QUICK_INVOICE) and ctx.can(Perm.CREATE_SALES_ORDERS))
        self.new_btn.clicked.connect(self._new)
        self.view_btn = QPushButton("View")
        self.view_btn.clicked.connect(lambda: self._with_id(lambda i: InvoiceView(self, ctx, i).exec()))
        self.open_btn = QPushButton("Open PDF")
        self.save_btn = QPushButton("Save PDF...")
        self.pay_btn = QPushButton("Record payment...")
        self.hist_btn = QPushButton("Payments")
        self.export_btn = QPushButton("Export CSV")
        self.pay_btn.setVisible(ctx.can(Perm.RECORD_PAYMENTS))
        self.language = language_box()
        self.open_btn.clicked.connect(lambda: self._with_id(
            lambda i: open_invoice_pdf(self, ctx, i, self.language.currentData())))
        self.save_btn.clicked.connect(lambda: self._with_id(
            lambda i: save_invoice_pdf(self, ctx, i, self.language.currentData())))
        self.pay_btn.clicked.connect(lambda: self._with_id(self._pay))
        self.hist_btn.clicked.connect(lambda: self._with_id(self._payments))
        self.export_btn.clicked.connect(lambda: self.table.export_csv(self, "invoices.csv"))
        filters = [self.search, self.status]
        self.dept_filter, self.mine = sales_filters(self, filters)
        cur = ctx.currency
        self.table = DataTable([Column("Invoice No."), Column("Date"), Column("Customer", stretch=True),
                                Column("Dept"), Column("Salesperson"), Column("Order"),
                                Column("Customer ref"), Column(f"Total ({cur})", True),
                                Column(f"Paid ({cur})", True), Column(f"Balance ({cur})", True),
                                Column("Due"), Column("Status")])
        self.table.activated_id.connect(
            lambda i: open_invoice_pdf(self, ctx, i, self.language.currentData()) if i else None)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.sort = self.sort_box(self.table, [
            ("Newest first", 0, True), ("Oldest first", 0, False), ("Customer A-Z", 2, False),
            ("Largest balance", 9, True), ("Due soonest", 10, False), ("Status", 11, False)])
        filters.append(self.sort)
        self.toolbar(*filters)
        self.toolbar(self.new_btn, self.view_btn, self.language, self.open_btn, self.save_btn,
                     self.pay_btn, self.hist_btn, self.export_btn, stretch_at=7)
        self.layout_.addWidget(self.table)
        self.limit_hint = self.limit_label()
        self.summary = QLabel()
        self.summary.setObjectName("Hint")
        self.layout_.addWidget(self.summary)
        self._status: dict[int, str] = {}

    def _with_id(self, fn):
        i = self.table.selected_id()
        if i:
            fn(i)

    def refresh(self):
        def load(s):
            t = today()
            out = []
            for inv in invoicing.list_invoices(
                    s, self.ctx.user, self.status.currentData(), self.search.text(),
                    department_id=self.dept_filter.currentData(),
                    salesperson_id=self.ctx.user.id if self.mine.isChecked() else None):
                st = inv.status_on(t)
                out.append((inv.id, [inv.number, inv.issue_date, inv.bill_to_name,
                                     inv.department.code if inv.department else "",
                                     inv.salesperson.full_name if inv.salesperson else "",
                                     inv.order.number,
                                     inv.customer_ref, (self.ctx.money(inv.total), inv.total),
                                     (self.ctx.money(inv.amount_paid), inv.amount_paid),
                                     (self.ctx.money(inv.balance), inv.balance), inv.due_date, st],
                            st, inv.balance))
            return out
        rows = run_service(self, load)
        if rows is None:
            return
        self._status = {r[0]: r[2] for r in rows}
        self.table.set_rows([(r[0], r[1]) for r in rows], status_col=11)
        self.show_limit(self.limit_hint, len(rows), invoicing.LIST_LIMIT)
        outstanding = sum((r[3] for r in rows), 0)
        overdue = sum((r[3] for r in rows if r[2] == "OVERDUE"), 0)
        self.summary.setText(f"{len(rows)} invoices shown  |  outstanding {self.ctx.money(outstanding)} "
                             f"{self.ctx.currency}  |  overdue {self.ctx.money(overdue)} {self.ctx.currency}")
        self._update_buttons()

    def _new(self):
        dlg = SalesOrderDialog(self, None, quick=True)
        if dlg.layout() is None or not dlg.exec() or not dlg.invoice:
            return
        self.ctx.data_changed()
        inv_id, number = dlg.invoice
        self.table.select_id(inv_id)
        if confirm(self, "Invoice issued", f"Invoice {number} has been issued. Open the PDF now?"):
            open_invoice_pdf(self, self.ctx, inv_id)

    def _update_buttons(self):
        st = self._status.get(self.table.selected_id())
        for b in (self.view_btn, self.open_btn, self.save_btn, self.hist_btn):
            b.setEnabled(st is not None)
        self.pay_btn.setEnabled(st is not None and st != "PAID")

    def _pay(self, invoice_id):
        dlg = PaymentDialog(self, self.ctx, invoice_id)
        if dlg.layout() is not None and dlg.exec():
            self.ctx.data_changed()

    def _payments(self, invoice_id):
        def load(s):
            inv = s.get(Invoice, invoice_id)
            def state(p):
                if not p.voided:
                    return "Counted"
                who = p.voided_by.full_name if p.voided_by else ""
                return f"VOIDED {fmt_date(p.voided_at)} {who}: {p.void_reason or ''}".strip()
            return inv.number, [(p.id, [p.payment_date, (self.ctx.money(p.amount), p.amount), p.method,
                                        p.reference, p.note,
                                        p.recorded_by.full_name if p.recorded_by else "", state(p)])
                                for p in inv.payments], {p.id for p in inv.payments if p.voided}
        data = run_service(self, load)
        if data is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Payments - {data[0]}")
        dlg.resize(1000, 380)
        lay = QVBoxLayout(dlg)
        t = DataTable([Column("Date"), Column(f"Amount ({self.ctx.currency})", True), Column("Method"),
                       Column("Reference"), Column("Note", stretch=True), Column("Recorded by"),
                       Column("Status")])
        voided = data[2]
        t.set_rows(data[1], row_colour=lambda pid: "#F3F4F6" if pid in voided else None)
        lay.addWidget(t)
        if voided:
            hint = QLabel("Voided payments stay on record for the audit trail but are not counted "
                          "in the amount paid.")
            hint.setObjectName("Hint")
            lay.addWidget(hint)
        bar = QHBoxLayout()
        if self.ctx.can(Perm.VIEW_FINANCIAL_REPORTS) and self.ctx.can(Perm.RECORD_PAYMENTS):
            void = QPushButton("Void selected payment...")
            void.setObjectName("Danger")

            def do_void():
                pid = t.selected_id()
                if not pid:
                    return
                if pid in voided:
                    QMessageBox.information(dlg, "Already voided", "This payment has already been voided.")
                    return
                reason, ok = QInputDialog.getText(dlg, "Void payment", "Reason for voiding this payment:")
                if ok and run_service(dlg, invoicing.void_payment, self.ctx.user, pid, reason) is not None:
                    self.ctx.data_changed()
                    dlg.accept()
            void.clicked.connect(do_void)
            bar.addWidget(void)
        bar.addStretch(1)
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        bar.addWidget(close)
        lay.addLayout(bar)
        dlg.exec()

