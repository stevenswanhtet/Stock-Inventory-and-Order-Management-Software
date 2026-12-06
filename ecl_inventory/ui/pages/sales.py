"""Customer orders: Draft -> Approved -> Picked -> Dispatched -> Invoiced."""
from __future__ import annotations

from decimal import Decimal

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from ... import db
from ...models import SalesOrder
from ...security import Perm
from ...services import catalog, inventory, invoicing, sales
from ...services.sales import SOStatus, line_amounts
from ..widgets import (Column, DataTable, Page, SearchCombo, confirm, fmt_date, fmt_rate,
                       primary_button, run_service)
from .lines import LineSpec, LinesEditor
from .purchasing import _products


class SalesOrderDialog(QDialog):
    def __init__(self, page: "SalesOrdersPage", order_id: int | None):
        super().__init__(page)
        self.ctx, self.order_id = page.ctx, order_id
        self.setWindowTitle("Edit customer order" if order_id else "New customer order")
        self.resize(1050, 620)
        data = run_service(self, self._load)
        if data is None:
            return
        customers, warehouses, self.products, order = data
        self.customer_addr = {cid: addr for _t, cid, addr in customers}
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.customer = SearchCombo([(t, cid) for t, cid, _a in customers], "Type to search customers...")
        self.warehouse = QComboBox()
        for text, wid in warehouses:
            self.warehouse.addItem(text, wid)
        self.ref = QLineEdit(order["customer_ref"] if order else "")
        self.ref.setPlaceholderText("Customer's own PO / reference number")
        self.address = QPlainTextEdit(order["delivery_address"] if order else "")
        self.address.setFixedHeight(50)
        self.address.setPlaceholderText("Leave blank to use the customer's delivery address")
        self.notes = QPlainTextEdit(order["notes"] if order else "")
        self.notes.setFixedHeight(50)
        form.addRow("Customer *", self.customer)
        form.addRow("Ship from warehouse *", self.warehouse)
        form.addRow("Customer reference", self.ref)
        form.addRow("Delivery address", self.address)
        form.addRow("Notes", self.notes)
        lay.addLayout(form)

        self.can_price = self.ctx.can(Perm.EDIT_PRODUCTS)
        d = self.ctx.decimals
        self.lines = LinesEditor(
            [LineSpec("Product", "product"), LineSpec("Available", "info", width=90),
             LineSpec("Quantity", "qty", width=90),
             LineSpec("Unit price", "money", editable=self.can_price, width=110),
             LineSpec("Disc %", "pct", width=70), LineSpec("Tax %", "info", width=60),
             LineSpec(f"Amount ({self.ctx.currency})", "info", width=130)],
            self.products, d, on_product=self._on_product, compute=self._compute)
        self.lines.changed.connect(self._total)
        self.lines.changed.connect(self._flag_shortfall)
        lay.addWidget(self.lines, 1)
        hint = QLabel("Stock is reserved batch-by-batch (first expiry, first out) when a manager "
                      "approves the order. 'Available' excludes expired and already-reserved stock.")
        hint.setObjectName("Hint")
        lay.addWidget(hint)

        if order:
            self.customer.set_value(order["customer_id"])
            self.warehouse.setCurrentIndex(self.warehouse.findData(order["warehouse_id"]))
            for pid, qty, price, disc in order["lines"]:
                r = self.lines.add_row({"Product": pid, "Quantity": qty, "Unit price": price,
                                        "Disc %": disc})
                self._fill_info(r, pid)
        else:
            self.lines.add_row()
        self.warehouse.currentIndexChanged.connect(lambda _i: self._refresh_availability())
        self.lines.recalc_all()

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Save as draft")
        bb.button(QDialogButtonBox.Save).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _load(self, s):
        custs = [(f"{c.code} - {c.name}", c.id, c.delivery_address or c.billing_address)
                 for c in catalog.list_customers(s, self.ctx.user)]
        whs = [(f"{w.code} - {w.name}", w.id) for w in catalog.list_warehouses(s)]
        prods = _products(s, self.ctx.user)
        order = None
        if self.order_id:
            o = s.get(SalesOrder, self.order_id)
            order = {"customer_id": o.customer_id, "warehouse_id": o.warehouse_id,
                     "customer_ref": o.customer_ref, "delivery_address": o.delivery_address,
                     "notes": o.notes,
                     "lines": [(l.product_id, l.quantity, l.unit_price, l.discount_pct) for l in o.lines]}
        return custs, whs, prods, order

    def _available(self, pid: int) -> int:
        wid = self.warehouse.currentData()
        if wid is None:
            return 0
        with db.session_scope() as s:
            return inventory.available_to_sell(s, pid, wid)

    def _on_product(self, _row, p):
        return {"Available": f"{self._available(p.id):,}", "Unit price": p.price,
                "Tax %": fmt_rate(p.tax)}

    def _fill_info(self, r, pid):
        p = self.products.get(pid)
        if p is None:
            return
        for c, spec in enumerate(self.lines.specs):
            if spec.title == "Available":
                self.lines._set_cell(r, c, f"{self._available(pid):,}")
            elif spec.title == "Tax %":
                self.lines._set_cell(r, c, fmt_rate(p.tax))

    def _refresh_availability(self):
        for r in range(self.lines.table.rowCount()):
            pid = self.lines.row_values(r)["Product"]
            if pid:
                self._fill_info(r, pid)

    def _amounts(self, v):
        p = self.products.get(v.get("Product"))
        if p is None:
            return None
        price = v.get("Unit price") if self.can_price else p.price
        return line_amounts(v.get("Quantity") or 0, Decimal(price or 0), v.get("Disc %") or Decimal(0),
                            p.tax, self.ctx.decimals)

    def _compute(self, v):
        a = self._amounts(v)
        return {f"Amount ({self.ctx.currency})": self.ctx.money(a.net) if a else ""}

    def _total(self):
        amts = [a for a in (self._amounts(v) for v in self.lines.all_values()) if a]
        net = sum((a.net for a in amts), Decimal(0))
        tax = sum((a.tax for a in amts), Decimal(0))
        self.lines.total_label.setText(
            f"Net {self.ctx.money(net)} &nbsp;+&nbsp; Tax {self.ctx.money(tax)} &nbsp;=&nbsp; "
            f"<b>Total {self.ctx.money(net + tax)} {self.ctx.currency}</b>")

    def _flag_shortfall(self):
        """Show 'Available' in red where the quantity ordered exceeds sellable stock."""
        from PySide6.QtGui import QBrush, QColor
        cols = {s.title: i for i, s in enumerate(self.lines.specs)}
        for r in range(self.lines.table.rowCount()):
            item = self.lines.table.item(r, cols["Available"])
            if item is None:
                continue
            v = self.lines.row_values(r)
            try:
                avail = int(str(v["Available"]).replace(",", "") or 0)
            except ValueError:
                avail = 0
            short = v["Product"] is not None and v["Quantity"] > avail
            item.setForeground(QBrush(QColor("#B91C1C" if short else "#1F2A24")))
            item.setToolTip("Not enough sellable stock in this warehouse" if short else "")

    def _save(self):
        if self.customer.value() is None or self.warehouse.currentData() is None:
            QMessageBox.warning(self, "Missing information", "Choose a customer and a warehouse.")
            return
        lines = [sales.SOLineInput(v["Product"], v["Quantity"], v["Disc %"],
                                   v["Unit price"] if self.can_price else None)
                 for v in self.lines.all_values() if v["Product"] is not None]
        res = run_service(self, lambda s: sales.save_order(
            s, self.ctx.user, customer_id=self.customer.value(),
            warehouse_id=self.warehouse.currentData(), lines=lines, customer_ref=self.ref.text(),
            delivery_address=self.address.toPlainText(), notes=self.notes.toPlainText(),
            order_id=self.order_id).number)
        if res:
            self.accept()


class SalesOrdersPage(Page):
    title = "Customer Orders"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.search = self.search_box("Search order no., customer or reference...")
        self.status = QComboBox()
        self.status.addItem("All statuses", None)
        for st in SOStatus.ALL:
            self.status.addItem(st.title(), st)
        self.status.currentIndexChanged.connect(lambda _i: self.refresh())
        self.new_btn = primary_button("New order")
        self.edit_btn = QPushButton("Edit")
        self.approve_btn = QPushButton("Approve && reserve stock")
        self.pick_btn = QPushButton("Mark picked")
        self.dispatch_btn = QPushButton("Dispatch")
        self.invoice_btn = QPushButton("Create invoice")
        self.view_btn = QPushButton("View / pick list")
        self.cancel_btn = QPushButton("Cancel order")
        self.cancel_btn.setObjectName("Danger")
        for b, perm in [(self.new_btn, Perm.CREATE_SALES_ORDERS), (self.edit_btn, Perm.CREATE_SALES_ORDERS),
                        (self.approve_btn, Perm.APPROVE_SALES_ORDERS), (self.pick_btn, Perm.PICK_DISPATCH),
                        (self.dispatch_btn, Perm.PICK_DISPATCH), (self.invoice_btn, Perm.CREATE_INVOICES),
                        (self.cancel_btn, Perm.CREATE_SALES_ORDERS)]:
            b.setVisible(ctx.can(perm))
        self.new_btn.clicked.connect(lambda: self._edit(None))
        self.edit_btn.clicked.connect(lambda: self._edit(self.table.selected_id()))
        self.approve_btn.clicked.connect(lambda: self._action(sales.approve_order,
                                                              "Approve this order and reserve stock?"))
        self.pick_btn.clicked.connect(lambda: self._action(sales.mark_picked))
        self.dispatch_btn.clicked.connect(lambda: self._action(
            sales.dispatch, "Confirm the goods have left the warehouse? Stock will be deducted."))
        self.invoice_btn.clicked.connect(self._invoice)
        self.cancel_btn.clicked.connect(lambda: self._action(
            sales.cancel_order, "Cancel this order? Any reserved stock will be released."))
        self.view_btn.clicked.connect(lambda: self._view(self.table.selected_id()))
        self.toolbar(self.search, self.status)
        self.toolbar(self.new_btn, self.edit_btn, self.approve_btn, self.pick_btn, self.dispatch_btn,
                     self.invoice_btn, self.view_btn, self.cancel_btn, stretch_at=7)
        self.show_money = ctx.can(Perm.VIEW_PRICES)
        cols = [Column("Order No."), Column("Date"), Column("Customer", stretch=True),
                Column("Reference"), Column("From"), Column("Lines", True)]
        if self.show_money:
            cols.append(Column(f"Total ({ctx.currency})", True))
        cols += [Column("Created by"), Column("Status")]
        self.table = DataTable(cols)
        self.table.activated_id.connect(self._view)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.layout_.addWidget(self.table)
        self._status: dict[int, str] = {}
        self._creator: dict[int, int | None] = {}

    def refresh(self):
        def load(s):
            out = []
            dec = self.ctx.decimals
            for o in sales.list_orders(s, self.ctx.user, self.status.currentData(), self.search.text()):
                cells = [o.number, o.order_date, o.customer.name, o.customer_ref, o.warehouse.code,
                         len(o.lines)]
                if self.show_money:
                    t = sales.order_totals(o, dec).total
                    cells.append((self.ctx.money(t), t))
                cells += [o.created_by.full_name if o.created_by else "", o.status]
                out.append((o.id, cells, o.status, o.created_by_id))
            return out
        rows = run_service(self, load)
        if rows is None:
            return
        self._status = {r[0]: r[2] for r in rows}
        self._creator = {r[0]: r[3] for r in rows}
        self.table.set_rows([(r[0], r[1]) for r in rows], status_col=self.table.columnCount() - 1)
        self._update_buttons()

    def _update_buttons(self):
        oid = self.table.selected_id()
        st = self._status.get(oid)
        mine = self._creator.get(oid) == self.ctx.user.id or self.ctx.can(Perm.APPROVE_SALES_ORDERS)
        self.edit_btn.setEnabled(st == SOStatus.DRAFT and mine)
        self.approve_btn.setEnabled(st == SOStatus.DRAFT)
        self.pick_btn.setEnabled(st == SOStatus.APPROVED)
        self.dispatch_btn.setEnabled(st == SOStatus.PICKED)
        self.invoice_btn.setEnabled(st == SOStatus.DISPATCHED)
        self.cancel_btn.setEnabled(
            (st == SOStatus.DRAFT and mine)
            or (st in (SOStatus.APPROVED, SOStatus.PICKED) and self.ctx.can(Perm.APPROVE_SALES_ORDERS)))
        self.view_btn.setEnabled(st is not None)

    def _edit(self, order_id):
        dlg = SalesOrderDialog(self, order_id)
        if dlg.layout() is not None and dlg.exec():
            self.ctx.data_changed()

    def _action(self, fn, question: str | None = None):
        oid = self.table.selected_id()
        if not oid:
            return
        if question and not confirm(self, "Please confirm", question):
            return
        if run_service(self, fn, self.ctx.user, oid) is not None:
            self.ctx.data_changed()

    def _invoice(self):
        oid = self.table.selected_id()
        if not oid or not confirm(self, "Create invoice", "Create the invoice for this order now?"):
            return
        inv = run_service(self, lambda s: (lambda i: (i.id, i.number))(
            invoicing.create_invoice(s, self.ctx.user, oid)))
        if inv:
            self.ctx.data_changed()
            from .invoices import open_invoice_pdf
            if confirm(self, "Invoice created", f"Invoice {inv[1]} created. Open the PDF now?"):
                open_invoice_pdf(self, self.ctx, inv[0])

    def _view(self, oid):
        if not oid:
            return
        money = self.show_money

        def load(s):
            o = s.get(SalesOrder, oid)
            who = lambda u: u.full_name if u else "-"  # noqa: E731
            head = (f"<h3>{o.number} <span style='color:#5F6B66'>({o.status.title()})</span></h3>"
                    f"<b>Customer:</b> {o.customer.name} &nbsp; <b>Ref:</b> {o.customer_ref or '-'}<br>"
                    f"<b>Ship from:</b> {o.warehouse.name}<br>"
                    f"<b>Deliver to:</b> {' '.join(o.delivery_address.split()) or '-'}<br>"
                    f"<b>Created:</b> {fmt_date(o.created_at)} by {who(o.created_by)} &nbsp; "
                    f"<b>Approved:</b> {fmt_date(o.approved_at) or '-'} {who(o.approved_by) if o.approved_by else ''}<br>"
                    f"<b>Picked:</b> {fmt_date(o.picked_at) or '-'} {who(o.picked_by) if o.picked_by else ''} &nbsp; "
                    f"<b>Dispatched:</b> {fmt_date(o.dispatched_at) or '-'} {who(o.dispatched_by) if o.dispatched_by else ''}"
                    + (f"<br><b>Invoice:</b> {o.invoice.number}" if o.invoice else "")
                    + (f"<br><b>Notes:</b> {o.notes}" if o.notes else ""))
            rows = []
            n = 0
            for l in o.lines:
                allocs = l.allocations or [None]
                for a in allocs:
                    n += 1
                    b = a.stock_level.batch if a else None
                    cells = [l.product.sku, l.product.display_name, b.batch_no if b else "(not yet allocated)",
                             b.expiry_date if b else "", a.quantity if a else l.quantity, l.product.unit]
                    if money:
                        am = line_amounts(a.quantity if a else l.quantity, l.unit_price, l.discount_pct,
                                          l.tax_rate, self.ctx.decimals)
                        cells += [(self.ctx.money(l.unit_price), l.unit_price), fmt_rate(l.discount_pct),
                                  (self.ctx.money(am.net), am.net)]
                    rows.append((n, cells))
            return head, rows
        data = run_service(self, load)
        if not data:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Customer order")
        dlg.resize(980, 520)
        lay = QVBoxLayout(dlg)
        lab = QLabel(data[0])
        lab.setWordWrap(True)
        lay.addWidget(lab)
        lay.addWidget(QLabel("<b>Pick list</b> (batches reserved first-expiry-first-out):"))
        cols = [Column("SKU"), Column("Product", stretch=True), Column("Batch"), Column("Expiry"),
                Column("Qty", True), Column("Unit")]
        if money:
            cols += [Column("Unit price", True), Column("Disc %", True), Column("Net amount", True)]
        t = DataTable(cols)
        t.set_rows(data[1])
        lay.addWidget(t)
        export = QPushButton("Export pick list (CSV)")
        export.clicked.connect(lambda: t.export_csv(dlg, "pick_list.csv"))
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        from PySide6.QtWidgets import QHBoxLayout
        bar = QHBoxLayout()
        bar.addWidget(export)
        bar.addStretch(1)
        bar.addWidget(close)
        lay.addLayout(bar)
        dlg.exec()
