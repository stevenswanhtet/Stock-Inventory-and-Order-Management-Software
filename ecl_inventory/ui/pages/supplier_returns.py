"""Supplier returns: send damaged / wrong goods back and follow up the refund."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...models import PurchaseOrder, SupplierReturn
from ...security import Perm
from ...services import supplier_returns as svc
from ...services.purchasing import POStatus
from ...services.supplier_returns import SRStatus
from ..widgets import (Column, DataTable, Page, date_edit, date_value, fmt_date, primary_button,
                       run_service)


def status_label(sr: SupplierReturn) -> str:
    if sr.status == SRStatus.CREDITED and sr.credit_used_on:
        return "Credit used"
    return SRStatus.LABEL[sr.status]


class SupplierReturnDialog(QDialog):
    """Choose what to send back from a received purchase order."""

    def __init__(self, parent, po_id: int):
        super().__init__(parent)
        self.ctx, self.po_id = parent.ctx, po_id
        data = run_service(self, lambda s: (s.get(PurchaseOrder, po_id).number,
                                            s.get(PurchaseOrder, po_id).supplier.name,
                                            svc.returnable_stock(s, self.ctx.user, po_id)))
        if data is None:
            return
        number, supplier, self.rows = data
        self.setWindowTitle(f"Return to supplier - {number}")
        self.resize(900, 460)
        lay = QVBoxLayout(self)
        intro = QLabel(f"Goods received on <b>{number}</b> from <b>{supplier}</b>. Enter how many "
                       "units go back. Units on hold (damaged on arrival) are taken first. The stock "
                       "leaves the warehouse when you save; the return then waits for the supplier's "
                       "refund, credit or replacement.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        if not self.rows:
            lay.addWidget(QLabel("<i>Nothing from this order is left in stock to return.</i>"))
        cols = ["Product", "Batch", "Expiry", "On hold", "Free", "Return qty"]
        self.table = QTableWidget(len(self.rows), len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        for c, w in enumerate([320, 110, 110, 80, 80, 110]):
            self.table.setColumnWidth(c, w)
        for r, row in enumerate(self.rows):
            for c, v in enumerate([row.product, row.batch_no, fmt_date(row.expiry_date),
                                   str(row.held), str(row.free)]):
                it = QTableWidgetItem(v)
                it.setFlags(Qt.ItemIsEnabled)
                self.table.setItem(r, c, it)
            spin = QSpinBox()
            spin.setRange(0, row.returnable)
            spin.setValue(row.held)
            self.table.setCellWidget(r, 5, spin)
        lay.addWidget(self.table, 1)
        form = QFormLayout()
        self.reason = QComboBox()
        self.reason.addItems(svc.RETURN_REASONS)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("e.g. 12 boxes crushed, photos sent to supplier on 3 Dec")
        form.addRow("Reason", self.reason)
        form.addRow("Notes", self.notes)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Return goods")
        bb.button(QDialogButtonBox.Ok).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _save(self):
        lines = [svc.ReturnLineInput(row.stock_level_id, self.table.cellWidget(r, 5).value())
                 for r, row in enumerate(self.rows)]
        res = run_service(self, lambda s: svc.create_return(
            s, self.ctx.user, self.po_id, lines, self.reason.currentText(), self.notes.text()).number)
        if res:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Return recorded",
                                    f"{res} recorded. Follow it up under Purchasing > Supplier Returns.")
            self.accept()


class SupplierReturnsPage(Page):
    title = "Supplier Returns"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.show_cost = ctx.can(Perm.VIEW_COSTS)
        self.search = self.search_box("Search return number or supplier...")
        self.status = QComboBox()
        self.status.addItem("All returns", None)
        for st in SRStatus.ALL:
            self.status.addItem(SRStatus.LABEL[st], st)
        self.status.currentIndexChanged.connect(lambda _i: self.refresh())
        self.new_btn = primary_button("New return...")
        self.new_btn.setToolTip("Choose a received purchase order to return goods from")
        self.refund_btn = QPushButton("Record refund / credit...")
        self.replace_btn = QPushButton("Receive replacement...")
        self.used_btn = QPushButton("Credit used on PO...")
        self.view_btn = QPushButton("View")
        self.summary_btn = QPushButton("By supplier")
        self.summary_btn.setToolTip("What each supplier still owes for returned goods")
        for b, perm in [(self.new_btn, Perm.CREATE_PURCHASE_ORDERS),
                        (self.refund_btn, Perm.APPROVE_PURCHASE_ORDERS),
                        (self.replace_btn, Perm.RECEIVE_GOODS),
                        (self.used_btn, Perm.APPROVE_PURCHASE_ORDERS),
                        (self.summary_btn, Perm.VIEW_COSTS)]:
            b.setVisible(ctx.can(perm))
        self.new_btn.clicked.connect(self._new)
        self.refund_btn.clicked.connect(self._settle)
        self.replace_btn.clicked.connect(self._replace)
        self.used_btn.clicked.connect(self._used)
        self.view_btn.clicked.connect(lambda: self._view(self.table.selected_id()))
        self.summary_btn.clicked.connect(self._summary)
        cols = [Column("Return No."), Column("Date"), Column("Supplier", stretch=True),
                Column("From PO"), Column("Reason"), Column("Units", True)]
        if self.show_cost:
            cols += [Column(f"Value ({ctx.currency})", True), Column("Settled", True)]
        cols += [Column("Status")]
        self.table = DataTable(cols)
        self.table.activated_id.connect(self._view)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.sort = self.sort_box(self.table, [("Newest first", 1, True), ("Oldest first", 1, False),
                                               ("Supplier A-Z", 2, False)]
                                  + ([("Value, highest first", 6, True)] if self.show_cost else []))
        self.toolbar(self.search, self.status, self.sort)
        self.toolbar(self.new_btn, self.refund_btn, self.replace_btn, self.used_btn, self.view_btn,
                     self.summary_btn, stretch_at=5)
        self.layout_.addWidget(self.table)
        self.note = QLabel()
        self.note.setObjectName("Hint")
        self.layout_.addWidget(self.note)
        self._rows: dict[int, tuple[str, str]] = {}

    def refresh(self):
        def load(s):
            out = []
            for sr in svc.list_returns(s, self.ctx.user, self.status.currentData(), self.search.text()):
                label = status_label(sr)
                cells = [sr.number, sr.return_date, sr.supplier.name,
                         sr.purchase_order.number if sr.purchase_order else "", sr.reason,
                         sum(l.quantity for l in sr.lines)]
                if self.show_cost:
                    cells += [(self.ctx.money(sr.total), sr.total),
                              (self.ctx.money(sr.settled_amount) if sr.status != SRStatus.AWAITING
                               else "", sr.settled_amount)]
                cells.append(label)
                out.append((sr.id, cells, sr.status, sr.credit_used_on,
                            sr.total if sr.status == SRStatus.AWAITING else 0))
            return out
        rows = run_service(self, load)
        if rows is None:
            return
        self._rows = {r[0]: (r[2], r[3]) for r in rows}
        self.table.set_rows([(r[0], r[1]) for r in rows], status_col=self.table.columnCount() - 1)
        waiting = [r for r in rows if r[2] == SRStatus.AWAITING]
        txt = f"{len(waiting)} return(s) awaiting the supplier"
        if self.show_cost and waiting:
            txt += f", worth {self.ctx.money(sum(r[4] for r in waiting))} {self.ctx.currency} at cost"
        self.note.setText(txt + ".")
        self._update_buttons()

    def _update_buttons(self):
        st, used = self._rows.get(self.table.selected_id(), (None, ""))
        self.refund_btn.setEnabled(st == SRStatus.AWAITING)
        self.replace_btn.setEnabled(st == SRStatus.AWAITING)
        self.used_btn.setEnabled(st == SRStatus.CREDITED and not used)
        self.view_btn.setEnabled(st is not None)

    def _new(self):
        pos = run_service(self, lambda s: [
            (f"{po.number} - {po.supplier.name} ({po.status.lower()})", po.id)
            for po in s.query(PurchaseOrder).filter(PurchaseOrder.status.in_(
                [POStatus.PARTIAL, POStatus.RECEIVED, POStatus.CLOSED]))
            .order_by(PurchaseOrder.id.desc()).limit(300)])
        if not pos:
            return
        label, ok = QInputDialog.getItem(self, "New supplier return",
                                         "Return goods received on purchase order:",
                                         [p[0] for p in pos], 0, False)
        if not ok:
            return
        po_id = dict(pos)[label]
        dlg = SupplierReturnDialog(self, po_id)
        if dlg.layout() is not None and dlg.exec():
            self.ctx.data_changed()

    def _settle(self):
        rid = self.table.selected_id()
        info = run_service(self, lambda s: (lambda r: (r.number, r.total))(s.get(SupplierReturn, rid)))
        if not info:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Refund or credit - {info[0]}")
        form = QFormLayout(dlg)
        kind = QComboBox()
        kind.addItem("Refund (money received)", SRStatus.REFUNDED)
        kind.addItem("Credit note (for a later order)", SRStatus.CREDITED)
        amount = QDoubleSpinBox()
        amount.setDecimals(self.ctx.decimals)
        amount.setRange(0, 10**12)
        amount.setGroupSeparatorShown(True)
        amount.setValue(float(info[1]))
        when = date_edit()
        method = QComboBox()
        method.addItems(svc.REFUND_METHODS)
        ref = QLineEdit()
        ref.setPlaceholderText("Bank reference or the supplier's credit note number")
        form.addRow("Settled by", kind)
        form.addRow(f"Amount ({self.ctx.currency})", amount)
        form.addRow("Date", when)
        form.addRow("Method", method)
        form.addRow("Reference", ref)
        kind.currentIndexChanged.connect(lambda _i: method.setEnabled(kind.currentData() == SRStatus.REFUNDED))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        form.addRow(bb)
        bb.rejected.connect(dlg.reject)

        def ok():
            if run_service(dlg, svc.settle, self.ctx.user, rid, kind.currentData(), amount.value(),
                           date_value(when), method.currentText(), ref.text()) is not None:
                dlg.accept()
        bb.accepted.connect(ok)
        if dlg.exec():
            self.ctx.data_changed()

    def _replace(self):
        rid = self.table.selected_id()
        lines = run_service(self, lambda s: [
            (l.batch.product_id, l.batch.product.display_name, l.quantity)
            for l in s.get(SupplierReturn, rid).lines])
        if not lines:
            return
        merged: dict[int, list] = {}
        for pid, name, q in lines:
            merged.setdefault(pid, [name, 0])[1] += q
        dlg = QDialog(self)
        dlg.setWindowTitle("Receive replacement goods")
        dlg.resize(760, 300)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Enter the batch number and expiry date printed on the replacement goods."))
        table = QTableWidget(len(merged), 5)
        table.setHorizontalHeaderLabels(["Product", "Returned", "Received", "Batch no.", "Expiry date"])
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(36)
        for c, w in enumerate([300, 90, 90, 130, 130]):
            table.setColumnWidth(c, w)
        pids = list(merged)
        for r, pid in enumerate(pids):
            name, q = merged[pid]
            for c, v in enumerate([name, str(q)]):
                it = QTableWidgetItem(v)
                it.setFlags(Qt.ItemIsEnabled)
                table.setItem(r, c, it)
            spin = QSpinBox()
            spin.setRange(0, q)
            spin.setValue(q)
            table.setCellWidget(r, 2, spin)
            table.setCellWidget(r, 3, QLineEdit())
            table.setCellWidget(r, 4, date_edit(None, allow_blank=True))
        lay.addWidget(table)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Receive into stock")
        lay.addWidget(bb)
        bb.rejected.connect(dlg.reject)

        def ok():
            receipts = []
            for r, pid in enumerate(pids):
                qty = table.cellWidget(r, 2).value()
                if not qty:
                    continue
                exp = date_value(table.cellWidget(r, 4), allow_blank=True)
                batch = table.cellWidget(r, 3).text().strip()
                if not batch or exp is None:
                    from PySide6.QtWidgets import QMessageBox
                    QMessageBox.warning(dlg, "Batch and expiry needed",
                                        "Enter the batch number and expiry date for each product.")
                    return
                receipts.append((pid, batch, exp, qty))
            if run_service(dlg, svc.receive_replacement, self.ctx.user, rid, receipts) is not None:
                dlg.accept()
        bb.accepted.connect(ok)
        if dlg.exec():
            self.ctx.data_changed()

    def _used(self):
        rid = self.table.selected_id()
        number, ok = QInputDialog.getText(self, "Credit used",
                                          "Purchase order number the credit was used on (e.g. PO-2026-00051):")
        if ok and number.strip() and run_service(self, svc.use_credit, self.ctx.user, rid, number):
            self.ctx.data_changed()

    def _view(self, rid):
        if not rid:
            return

        def load(s):
            sr = s.get(SupplierReturn, rid)
            m = self.ctx.money
            head = (f"<h3>{sr.number} <span style='color:#5F6B66'>({status_label(sr)})</span></h3>"
                    f"<b>Supplier:</b> {sr.supplier.name}<br>"
                    f"<b>From:</b> {sr.purchase_order.number if sr.purchase_order else '-'} "
                    f"@ {sr.warehouse.name}<br>"
                    f"<b>Returned:</b> {fmt_date(sr.return_date)} by "
                    f"{sr.created_by.full_name if sr.created_by else '-'}<br>"
                    f"<b>Reason:</b> {sr.reason}" + (f" - {sr.notes}" if sr.notes else ""))
            if sr.status != SRStatus.AWAITING:
                head += (f"<br><b>Settled:</b> {fmt_date(sr.settled_date)}"
                         + (f", {m(sr.settled_amount)} {self.ctx.currency}" if self.show_cost else "")
                         + (f" by {sr.settle_method}" if sr.settle_method else "")
                         + (f", ref. {sr.settle_reference}" if sr.settle_reference else "")
                         + (f"<br><b>Credit used on:</b> {sr.credit_used_on}" if sr.credit_used_on else ""))
            rows = []
            for l in sr.lines:
                cells = [l.batch.product.sku, l.batch.product.display_name, l.batch.batch_no,
                         l.batch.expiry_date, l.quantity, "Yes" if l.from_hold else ""]
                if self.show_cost:
                    cells += [(m(l.unit_cost), l.unit_cost), (m(l.unit_cost * l.quantity), l.unit_cost * l.quantity)]
                rows.append((l.id, cells))
            return head, rows
        data = run_service(self, load)
        if not data:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Supplier return")
        dlg.resize(860, 440)
        lay = QVBoxLayout(dlg)
        lab = QLabel(data[0])
        lab.setWordWrap(True)
        lay.addWidget(lab)
        cols = [Column("SKU"), Column("Product", stretch=True), Column("Batch"), Column("Expiry"),
                Column("Qty", True), Column("From hold")]
        if self.show_cost:
            cols += [Column("Unit cost", True), Column("Amount", True)]
        t = DataTable(cols)
        t.set_rows(data[1])
        lay.addWidget(t)
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close, alignment=Qt.AlignRight)
        dlg.exec()

    def _summary(self):
        rows = run_service(self, lambda s: svc.summary(s, self.ctx.user))
        if rows is None:
            return
        m = self.ctx.money
        dlg = QDialog(self)
        dlg.setWindowTitle("Supplier returns by supplier")
        dlg.resize(900, 420)
        lay = QVBoxLayout(dlg)
        t = DataTable([Column("Supplier", stretch=True), Column("Returns", True),
                       Column("Value returned", True), Column("Awaiting", True),
                       Column("Refunded", True), Column("Unused credit", True), Column("Replaced", True)])
        t.set_rows([(i, [r.supplier, r.returns, (m(r.value), r.value), (m(r.awaiting), r.awaiting),
                         (m(r.refunded), r.refunded), (m(r.credit_unused), r.credit_unused),
                         (m(r.replaced), r.replaced)]) for i, r in enumerate(rows)])
        lay.addWidget(t)
        hint = QLabel(f"Amounts in {self.ctx.currency}, at purchase cost. Awaiting + unused credit "
                      "is what suppliers still owe you.")
        hint.setObjectName("Hint")
        lay.addWidget(hint)
        bar = QHBoxLayout()
        export = QPushButton("Export CSV")
        export.clicked.connect(lambda: t.export_csv(dlg, "supplier_returns.csv"))
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        bar.addWidget(export)
        bar.addStretch(1)
        bar.addWidget(close)
        lay.addLayout(bar)
        dlg.exec()


__all__ = ["SupplierReturnDialog", "SupplierReturnsPage"]
