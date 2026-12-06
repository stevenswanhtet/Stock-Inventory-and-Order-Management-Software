"""Stock on hand by batch and warehouse, with adjustments and transfers."""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QPushButton, QSpinBox, QVBoxLayout)

from ...security import Perm
from ...services import catalog, inventory
from ..widgets import (Column, DataTable, Page, expiry_colour, fmt_date, primary_button,
                       run_service)


class StockPage(Page):
    title = "Stock"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.search = self.search_box("Search product, SKU or batch...")
        self.warehouse = QComboBox()
        self.warehouse.currentIndexChanged.connect(lambda _i: self.refresh())
        self.expiry = QComboBox()
        for text, days in [("All expiry dates", None), ("Expired", 0), ("Expiring in 30 days", 30),
                           ("Expiring in 90 days", 90), ("Expiring in 180 days", 180)]:
            self.expiry.addItem(text, days)
        self.expiry.currentIndexChanged.connect(lambda _i: self.refresh())
        self.adjust_btn = QPushButton("Adjust...")
        self.transfer_btn = QPushButton("Transfer...")
        self.history_btn = QPushButton("Movement history")
        self.export_btn = QPushButton("Export CSV")
        self.adjust_btn.setVisible(ctx.can(Perm.ADJUST_STOCK))
        self.transfer_btn.setVisible(ctx.can(Perm.TRANSFER_STOCK))
        self.adjust_btn.clicked.connect(self.adjust)
        self.transfer_btn.clicked.connect(self.transfer)
        self.history_btn.clicked.connect(self.history)
        self.export_btn.clicked.connect(lambda: self.table.export_csv(self, "stock.csv"))
        self.toolbar(self.search, self.warehouse, self.expiry)
        self.toolbar(self.adjust_btn, self.transfer_btn, self.history_btn, self.export_btn, stretch_at=3)
        legend = QLabel("Rows in <span style='background:#FDE2E1'>&nbsp;red&nbsp;</span> are expired; "
                        "<span style='background:#FFF4D6'>&nbsp;amber&nbsp;</span> expire within the "
                        "warning period. Stock is allocated to orders first-expiry-first-out.")
        legend.setObjectName("Hint")
        self.layout_.addWidget(legend)
        cols = [Column("SKU"), Column("Product", stretch=True), Column("Batch"), Column("Expiry"),
                Column("Days left", True), Column("Warehouse"), Column("On hand", True),
                Column("Reserved", True), Column("Available", True), Column("Unit")]
        if ctx.can(Perm.VIEW_COSTS):
            cols.append(Column(f"Value ({ctx.currency})", True))
        self.table = DataTable(cols)
        self.table.activated_id.connect(lambda _id: self.history())
        self.layout_.addWidget(self.table)
        self.total_label = QLabel()
        self.total_label.setObjectName("Hint")
        self.layout_.addWidget(self.total_label)
        self._warehouses_loaded = False

    def _load_warehouses(self):
        whs = run_service(self, lambda s: [(f"{w.code} - {w.name}", w.id)
                                           for w in catalog.list_warehouses(s)]) or []
        self.warehouse.blockSignals(True)
        current = self.warehouse.currentData()
        self.warehouse.clear()
        self.warehouse.addItem("All warehouses", None)
        for text, wid in whs:
            self.warehouse.addItem(text, wid)
        idx = self.warehouse.findData(current)
        self.warehouse.setCurrentIndex(max(idx, 0))
        self.warehouse.blockSignals(False)

    def refresh(self):
        if not self._warehouses_loaded:
            self._load_warehouses()
            self._warehouses_loaded = True
        days = self.expiry.currentData()
        rows = run_service(self, lambda s: inventory.list_stock(
            s, self.ctx.user, search=self.search.text(), warehouse_id=self.warehouse.currentData(),
            expiring_within_days=days))
        if rows is None:
            return
        self._rows = {r.stock_level_id: r for r in rows}
        data = []
        total_value = 0
        for r in rows:
            d = r.days_to_expiry()
            cells = [r.sku, r.product, r.batch_no, r.expiry_date, (str(d) if d > 0 else "EXPIRED", d),
                     r.warehouse, r.quantity, r.reserved, r.available, r.unit]
            if self.ctx.can(Perm.VIEW_COSTS):
                v = r.unit_cost * r.quantity
                total_value += v
                cells.append((self.ctx.money(v), v))
            data.append((r.stock_level_id, cells))
        warn = self.ctx.expiry_warning_days
        self.table.set_rows(data, row_colour=lambda sid: expiry_colour(self._rows[sid].expiry_date, warn))
        summary = f"{len(rows)} batch lines, {sum(r.quantity for r in rows):,} units on hand"
        if self.ctx.can(Perm.VIEW_COSTS):
            summary += f", stock value {self.ctx.money(total_value)} {self.ctx.currency} (at cost)"
        self.total_label.setText(summary)

    def _selected(self):
        sid = self.table.selected_id()
        if sid is None:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Select a row", "Select a batch line first.")
        return sid

    def adjust(self):
        sid = self._selected()
        if sid is None:
            return
        row = self._rows[sid]
        dlg = QDialog(self)
        dlg.setWindowTitle("Stock adjustment")
        form = QFormLayout(dlg)
        form.addRow("Product", QLabel(f"<b>{row.product}</b>"))
        form.addRow("Batch / Warehouse", QLabel(f"{row.batch_no}  @  {row.warehouse}"))
        form.addRow("Current", QLabel(f"{row.quantity} on hand, {row.reserved} reserved"))
        qty = QSpinBox()
        qty.setRange(-row.quantity, 1_000_000)
        qty.setPrefix("+/- ")
        reason = QComboBox()
        reason.addItems(inventory.ADJUSTMENT_REASONS)
        note = QLineEdit()
        form.addRow("Change in quantity", qty)
        form.addRow("Reason", reason)
        form.addRow("Note", note)
        hint = QLabel("Use a negative number to remove stock (damaged, expired, recalled...).")
        hint.setObjectName("Hint")
        form.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        form.addRow(bb)
        bb.rejected.connect(dlg.reject)

        def ok():
            if run_service(dlg, inventory.adjust_stock, self.ctx.user, sid, qty.value(),
                           reason.currentText(), note.text()) is not None:
                dlg.accept()
        bb.accepted.connect(ok)
        if dlg.exec():
            self.ctx.data_changed()

    def transfer(self):
        sid = self._selected()
        if sid is None:
            return
        row = self._rows[sid]
        dlg = QDialog(self)
        dlg.setWindowTitle("Transfer stock")
        form = QFormLayout(dlg)
        form.addRow("Product", QLabel(f"<b>{row.product}</b>"))
        form.addRow("Batch", QLabel(f"{row.batch_no} (expires {fmt_date(row.expiry_date)})"))
        form.addRow("From", QLabel(f"{row.warehouse}  -  {row.available} available"))
        dest = QComboBox()
        for text, wid in run_service(self, lambda s: [(f"{w.code} - {w.name}", w.id)
                                                      for w in catalog.list_warehouses(s)]) or []:
            if wid != row.warehouse_id:
                dest.addItem(text, wid)
        qty = QSpinBox()
        qty.setRange(1, max(row.available, 1))
        note = QLineEdit()
        form.addRow("To warehouse", dest)
        form.addRow("Quantity", qty)
        form.addRow("Note", note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        form.addRow(bb)
        bb.rejected.connect(dlg.reject)

        def ok():
            if dest.currentData() is None:
                return
            if run_service(dlg, inventory.transfer_stock, self.ctx.user, sid, dest.currentData(),
                           qty.value(), note.text()) is not None:
                dlg.accept()
        bb.accepted.connect(ok)
        if dlg.exec():
            self.ctx.data_changed()

    def history(self):
        sid = self.table.selected_id()
        rows = run_service(self, lambda s: [
            (m.id, [m.timestamp, m.batch.product.sku, m.batch.batch_no, m.warehouse.code,
                    m.movement_type, (f"{m.quantity:+,}", m.quantity), m.reference, m.note,
                    m.user.full_name if m.user else ""])
            for m in inventory.movement_history(s, self.ctx.user, sid)])
        if rows is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Stock movement history" + (" (selected batch)" if sid else " (latest 500)"))
        dlg.resize(1000, 520)
        lay = QVBoxLayout(dlg)
        t = DataTable([Column("When"), Column("SKU"), Column("Batch"), Column("Warehouse"),
                       Column("Type"), Column("Qty", True), Column("Reference"),
                       Column("Note", stretch=True), Column("User")])
        t.set_rows(rows)
        lay.addWidget(t)
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close)
        dlg.exec()
