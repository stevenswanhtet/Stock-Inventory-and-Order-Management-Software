"""Purchase orders: create, approve, receive goods (with batch & expiry)."""
from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...clock import today as _today
from ...models import PurchaseOrder
from ...security import Perm
from ...services import catalog, purchasing
from ...services.purchasing import POStatus
from ..widgets import (Column, DataTable, Page, confirm, date_edit, date_value, fmt_date,
                       primary_button, run_service)
from .lines import LineSpec, LinesEditor, ProductInfo


def _products(s, user) -> dict[int, ProductInfo]:
    return {p.id: ProductInfo(p.id, f"{p.sku} - {p.display_name}", p.unit, p.sell_price,
                              p.cost_price, p.tax_rate)
            for p in catalog.list_products(s, user)}


class PurchaseOrderDialog(QDialog):
    def __init__(self, page: "PurchaseOrdersPage", po_id: int | None):
        super().__init__(page)
        self.page, self.ctx, self.po_id = page, page.ctx, po_id
        self.setWindowTitle("Edit purchase order" if po_id else "New purchase order")
        self.resize(900, 560)
        data = run_service(self, self._load)
        if data is None:
            return
        suppliers, warehouses, products, po = data
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.supplier = QComboBox()
        for text, sid in suppliers:
            self.supplier.addItem(text, sid)
        self.warehouse = QComboBox()
        for text, wid in warehouses:
            self.warehouse.addItem(text, wid)
        self.expected = date_edit(po["expected_date"] if po else None, allow_blank=True)
        self.ref = QLineEdit(po["supplier_ref"] if po else "")
        self.notes = QPlainTextEdit(po["notes"] if po else "")
        self.notes.setFixedHeight(54)
        form.addRow("Supplier *", self.supplier)
        form.addRow("Deliver to warehouse *", self.warehouse)
        form.addRow("Expected delivery", self.expected)
        form.addRow("Supplier reference", self.ref)
        form.addRow("Notes", self.notes)
        lay.addLayout(form)
        cur = self.ctx.currency
        self.lines = LinesEditor(
            [LineSpec("Product", "product"), LineSpec("Quantity", "qty"),
             LineSpec(f"Unit cost ({cur})", "money", width=130),
             LineSpec(f"Amount ({cur})", "info", width=140)],
            products, self.ctx.decimals,
            on_product=lambda _r, p: {f"Unit cost ({cur})": p.cost},
            compute=lambda v: {f"Amount ({cur})": self.ctx.money(
                (v.get("Quantity") or 0) * (v.get(f"Unit cost ({cur})") or Decimal(0)))})
        self.lines.changed.connect(self._total)
        lay.addWidget(self.lines, 1)
        if po:
            self.supplier.setCurrentIndex(self.supplier.findData(po["supplier_id"]))
            self.warehouse.setCurrentIndex(self.warehouse.findData(po["warehouse_id"]))
            for ln in po["lines"]:
                self.lines.add_row({"Product": ln[0], "Quantity": ln[1], f"Unit cost ({cur})": ln[2]})
        else:
            self.lines.add_row()
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._total()

    def _load(self, s):
        sups = [(f"{x.code} - {x.name}", x.id) for x in catalog.list_suppliers(s, self.ctx.user)]
        whs = [(w.label, w.id) for w in catalog.list_warehouses(s)]
        prods = _products(s, self.ctx.user)
        po = None
        if self.po_id:
            o = s.get(PurchaseOrder, self.po_id)
            po = {"supplier_id": o.supplier_id, "warehouse_id": o.warehouse_id,
                  "expected_date": o.expected_date, "supplier_ref": o.supplier_ref, "notes": o.notes,
                  "lines": [(l.product_id, l.quantity, l.unit_cost) for l in o.lines]}
        return sups, whs, prods, po

    def _total(self):
        cur = self.ctx.currency
        total = sum(((v.get("Quantity") or 0) * (v.get(f"Unit cost ({cur})") or 0)
                     for v in self.lines.all_values()), Decimal(0))
        self.lines.total_label.setText(f"<b>Order total: {self.ctx.money(total)} {cur}</b>")

    def _save(self):
        cur = self.ctx.currency
        lines = [purchasing.POLineInput(v["Product"], v["Quantity"], v[f"Unit cost ({cur})"])
                 for v in self.lines.all_values() if v["Product"] is not None]
        if self.supplier.currentData() is None or self.warehouse.currentData() is None:
            QMessageBox.warning(self, "Missing information", "Choose a supplier and a warehouse.")
            return
        res = run_service(self, lambda s: purchasing.save_purchase_order(
            s, self.ctx.user, supplier_id=self.supplier.currentData(),
            warehouse_id=self.warehouse.currentData(), lines=lines,
            expected_date=date_value(self.expected, allow_blank=True),
            supplier_ref=self.ref.text(), notes=self.notes.toPlainText(), po_id=self.po_id).number)
        if res:
            self.accept()


class ReceiveDialog(QDialog):
    """Receive goods against a PO. A line can be split across several batches."""

    COLS = ["Product", "Outstanding", "Receive qty", "Batch no.", "Expiry date", "Mfg date (optional)", "Damaged / on hold"]

    def __init__(self, page: "PurchaseOrdersPage", po_id: int):
        super().__init__(page)
        self.ctx, self.po_id = page.ctx, po_id
        info = run_service(self, lambda s: self._load(s))
        if info is None:
            return
        number, supplier, self.po_lines = info
        self.setWindowTitle(f"Receive goods - {number}")
        self.resize(980, 460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{number}</b> from {supplier}. Enter the batch number and expiry "
                             "date exactly as printed on the packaging. Count damaged units under "
                             "<b>Damaged / on hold</b>: they are kept apart and never sold."))
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.setColumnWidth(0, 300)
        for c, w in enumerate([300, 90, 100, 140, 130, 150, 130]):
            self.table.setColumnWidth(c, w)
        lay.addWidget(self.table, 1)
        for ln in self.po_lines:
            if ln["outstanding"] > 0:
                self._add_row(ln)
        bar = QHBoxLayout()
        split = QPushButton("Split selected line into another batch")
        split.clicked.connect(self._split)
        bar.addWidget(split)
        bar.addStretch(1)
        lay.addLayout(bar)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Receive into stock")
        bb.button(QDialogButtonBox.Ok).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _load(self, s):
        po = s.get(PurchaseOrder, self.po_id)
        lines = [{"id": l.id, "label": f"{l.product.sku} - {l.product.display_name}",
                  "outstanding": l.outstanding} for l in po.lines]
        return po.number, po.supplier.name, lines

    def _add_row(self, ln: dict, qty: int | None = None) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        item = QTableWidgetItem(ln["label"])
        item.setData(Qt.UserRole, ln["id"])
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.table.setItem(r, 0, item)
        out = QTableWidgetItem(str(ln["outstanding"]))
        out.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r, 1, out)
        spin = QSpinBox()
        spin.setRange(0, ln["outstanding"])
        spin.setValue(ln["outstanding"] if qty is None else qty)
        self.table.setCellWidget(r, 2, spin)
        self.table.setCellWidget(r, 3, QLineEdit())
        exp = date_edit(None, allow_blank=True)  # must be typed from the pack, never defaulted
        exp.setMinimumDate(_today())
        exp.setDate(exp.minimumDate())
        self.table.setCellWidget(r, 4, exp)
        self.table.setCellWidget(r, 5, date_edit(None, allow_blank=True))
        hold = QSpinBox()
        hold.setRange(0, ln["outstanding"])
        hold.setToolTip("Units damaged or not fit to sell: received but kept on hold. Return them "
                        "with Supplier Returns.")
        self.table.setCellWidget(r, 6, hold)

    def _split(self):
        r = self.table.currentRow()
        if r < 0:
            return
        line_id = self.table.item(r, 0).data(Qt.UserRole)
        ln = next(l for l in self.po_lines if l["id"] == line_id)
        self._add_row(ln, qty=0)

    def _save(self):
        receipts = []
        for r in range(self.table.rowCount()):
            qty = self.table.cellWidget(r, 2).value()
            if not qty:
                continue
            batch = self.table.cellWidget(r, 3).text().strip()
            if not batch:
                QMessageBox.warning(self, "Batch number required",
                                    f"Enter the batch number for {self.table.item(r, 0).text()}.")
                return
            expiry = date_value(self.table.cellWidget(r, 4), allow_blank=True)
            if expiry is None:
                QMessageBox.warning(self, "Expiry date required",
                                    f"Enter the expiry date for batch {batch}.")
                return
            receipts.append(purchasing.ReceiptInput(
                line_id=self.table.item(r, 0).data(Qt.UserRole), quantity=qty, batch_no=batch,
                expiry_date=expiry,
                manufacture_date=date_value(self.table.cellWidget(r, 5), allow_blank=True),
                hold=min(self.table.cellWidget(r, 6).value(), qty)))
        if not receipts:
            QMessageBox.warning(self, "Nothing to receive", "Enter a quantity on at least one line.")
            return
        if run_service(self, purchasing.receive_purchase_order, self.ctx.user, self.po_id,
                       receipts) is not None:
            self.accept()


class PurchaseOrdersPage(Page):
    title = "Purchase Orders"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.search = self.search_box("Search PO number or supplier...")
        self.status = QComboBox()
        self.status.addItem("All statuses", None)
        for st in POStatus.ALL:
            self.status.addItem(st.title(), st)
        self.status.currentIndexChanged.connect(lambda _i: self.refresh())
        self.new_btn = primary_button("New PO")
        self.edit_btn = QPushButton("Edit")
        self.approve_btn = QPushButton("Approve")
        self.receive_btn = QPushButton("Receive goods...")
        self.close_btn = QPushButton("Close short...")
        self.close_btn.setToolTip("Close a partly received order when the supplier will not send the rest")
        self.return_btn = QPushButton("Return to supplier...")
        self.return_btn.setToolTip("Send damaged or wrong goods from this order back for a refund, "
                                   "credit or replacement")
        self.cancel_btn = QPushButton("Cancel PO")
        self.cancel_btn.setObjectName("Danger")
        self.view_btn = QPushButton("View")
        for b, perm in [(self.new_btn, Perm.CREATE_PURCHASE_ORDERS), (self.edit_btn, Perm.CREATE_PURCHASE_ORDERS),
                        (self.approve_btn, Perm.APPROVE_PURCHASE_ORDERS),
                        (self.receive_btn, Perm.RECEIVE_GOODS),
                        (self.close_btn, Perm.APPROVE_PURCHASE_ORDERS),
                        (self.return_btn, Perm.CREATE_PURCHASE_ORDERS),
                        (self.cancel_btn, Perm.CREATE_PURCHASE_ORDERS)]:
            b.setVisible(ctx.can(perm))
        self.new_btn.clicked.connect(lambda: self._edit(None))
        self.edit_btn.clicked.connect(lambda: self._edit(self.table.selected_id()))
        self.approve_btn.clicked.connect(self._approve)
        self.receive_btn.clicked.connect(self._receive)
        self.cancel_btn.clicked.connect(self._cancel)
        self.close_btn.clicked.connect(self._close_short)
        self.return_btn.clicked.connect(self._return)
        self.view_btn.clicked.connect(lambda: self._view(self.table.selected_id()))
        cols = [Column("PO No."), Column("Date"), Column("Supplier", stretch=True), Column("Warehouse"),
                Column("Expected"), Column("Lines", True), Column("Received", True)]
        if ctx.can(Perm.VIEW_COSTS):
            cols.append(Column(f"Total ({ctx.currency})", True))
        cols.append(Column("Status"))
        self.table = DataTable(cols)
        self.table.activated_id.connect(self._view)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        opts = [("Newest first", 0, True), ("Oldest first", 0, False), ("Supplier A-Z", 2, False),
                ("Expected soonest", 4, False), ("Status", len(cols) - 1, False)]
        if ctx.can(Perm.VIEW_COSTS):
            opts.insert(3, ("Largest total", len(cols) - 2, True))
        self.sort = self.sort_box(self.table, opts)
        self.toolbar(self.search, self.status, self.sort)
        self.toolbar(self.new_btn, self.edit_btn, self.approve_btn, self.receive_btn, self.view_btn,
                     self.return_btn, self.close_btn, self.cancel_btn, stretch_at=5)
        self.layout_.addWidget(self.table)
        self.limit_hint = self.limit_label()
        self._status: dict[int, str] = {}

    def refresh(self):
        def load(s):
            out = []
            for po in purchasing.list_purchase_orders(s, self.ctx.user, self.status.currentData(),
                                                      self.search.text()):
                ordered = sum(l.quantity for l in po.lines)
                rec = sum(l.quantity_received for l in po.lines)
                cells = [po.number, po.order_date, po.supplier.name, po.warehouse.code,
                         po.expected_date or ("—", "9999"), len(po.lines), (f"{rec:,} / {ordered:,}", rec)]
                if self.ctx.can(Perm.VIEW_COSTS):
                    t = purchasing.po_total(po)
                    cells.append((self.ctx.money(t), t))
                cells.append(po.status)
                out.append((po.id, cells, po.status))
            return out
        rows = run_service(self, load)
        if rows is None:
            return
        self._status = {r[0]: r[2] for r in rows}
        self.table.set_rows([(r[0], r[1]) for r in rows], status_col=self.table.columnCount() - 1)
        self.show_limit(self.limit_hint, len(rows), purchasing.LIST_LIMIT)
        self._update_buttons()

    def _update_buttons(self):
        st = self._status.get(self.table.selected_id())
        self.edit_btn.setEnabled(st == POStatus.DRAFT)
        self.approve_btn.setEnabled(st == POStatus.DRAFT)
        self.receive_btn.setEnabled(st in POStatus.OPEN)
        self.cancel_btn.setEnabled(st in (POStatus.DRAFT, POStatus.APPROVED))
        self.close_btn.setEnabled(st == POStatus.PARTIAL)
        self.return_btn.setEnabled(st in (POStatus.PARTIAL, POStatus.RECEIVED, POStatus.CLOSED))
        self.view_btn.setEnabled(st is not None)

    def _edit(self, po_id):
        dlg = PurchaseOrderDialog(self, po_id)
        if dlg.layout() is not None and dlg.exec():
            self.ctx.data_changed()

    def _approve(self):
        po_id = self.table.selected_id()
        if po_id and run_service(self, purchasing.approve_purchase_order, self.ctx.user, po_id):
            self.ctx.data_changed()

    def _receive(self):
        po_id = self.table.selected_id()
        if po_id:
            dlg = ReceiveDialog(self, po_id)
            if dlg.layout() is not None and dlg.exec():
                self.ctx.data_changed()

    def _cancel(self):
        po_id = self.table.selected_id()
        if po_id and confirm(self, "Cancel purchase order", "Cancel this purchase order?"):
            if run_service(self, purchasing.cancel_purchase_order, self.ctx.user, po_id):
                self.ctx.data_changed()

    def _close_short(self):
        po_id = self.table.selected_id()
        if not po_id:
            return
        reason, ok = QInputDialog.getText(
            self, "Close short", "The rest of this order will not be delivered. Reason "
            "(e.g. supplier out of stock):")
        if ok and run_service(self, purchasing.close_short, self.ctx.user, po_id, reason):
            self.ctx.data_changed()

    def _return(self):
        po_id = self.table.selected_id()
        if not po_id:
            return
        from .supplier_returns import SupplierReturnDialog
        dlg = SupplierReturnDialog(self, po_id)
        if dlg.layout() is not None and dlg.exec():
            self.ctx.data_changed()

    def _view(self, po_id):
        if not po_id:
            return
        show_cost = self.ctx.can(Perm.VIEW_COSTS)

        def load(s):
            po = s.get(PurchaseOrder, po_id)
            head = (f"<h3>{po.number} <span style='color:#5F6B66'>({po.status.title()})</span></h3>"
                    f"<b>Supplier:</b> {po.supplier.name}<br><b>Warehouse:</b> {po.warehouse.name}<br>"
                    f"<b>Ordered:</b> {fmt_date(po.order_date)} by "
                    f"{po.created_by.full_name if po.created_by else '-'}<br>"
                    f"<b>Approved:</b> {fmt_date(po.approved_at) or '-'}"
                    f"{' by ' + po.approved_by.full_name if po.approved_by else ''}<br>"
                    f"<b>Supplier ref:</b> {po.supplier_ref or '-'}<br><b>Notes:</b> {po.notes or '-'}"
                    + (f"<br><b>Closed short:</b> {po.close_reason}" if po.close_reason else ""))
            rows = []
            for l in po.lines:
                cells = [l.product.sku, l.product.display_name, l.quantity, l.quantity_received,
                         l.outstanding]
                if show_cost:
                    cells += [(self.ctx.money(l.unit_cost), l.unit_cost),
                              (self.ctx.money(l.unit_cost * l.quantity), l.unit_cost * l.quantity)]
                rows.append((l.id, cells))
            return head, rows
        data = run_service(self, load)
        if not data:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Purchase order")
        dlg.resize(820, 460)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(data[0]))
        cols = [Column("SKU"), Column("Product", stretch=True), Column("Ordered", True),
                Column("Received", True), Column("Outstanding", True)]
        if show_cost:
            cols += [Column("Unit cost", True), Column("Amount", True)]
        t = DataTable(cols)
        t.set_rows(data[1])
        lay.addWidget(t)
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close, alignment=Qt.AlignRight)
        dlg.exec()
