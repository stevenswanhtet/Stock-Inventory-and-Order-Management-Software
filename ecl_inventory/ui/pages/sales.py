"""Customer orders: Draft -> Approved -> Picked -> Dispatched -> Invoiced."""
from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ... import db
from ...clock import today as _today
from ...models import SalesOrder
from ...security import Perm
from ...services import catalog, inventory, invoicing, sales
from ...services.sales import (
    DISCOUNT_REASONS,
    EXTRA_AMOUNT,
    EXTRA_PCT,
    NO_EXTRA,
    SOStatus,
    line_amounts,
    price_lines,
    sum_amounts,
)
from ..widgets import (
    Column,
    DataTable,
    Page,
    SearchCombo,
    confirm,
    date_edit,
    date_value,
    fmt_date,
    fmt_rate,
    primary_button,
    run_service,
)
from .attachments import ATTACHMENTS_ENABLED, AttachmentsPanel
from .lines import LinesEditor, LineSpec
from .purchasing import _products

# Sort order of the 'Paid' column: what needs chasing first.
PAID_ORDER = {"Overdue": 0, "Unpaid": 1, "Part paid": 2, "Paid": 3, "—": 4, "Cancelled": 5}
PAID_COLOURS = {"Overdue": "#B91C1C", "Unpaid": "#B45309", "Part paid": "#1D4ED8", "Paid": "#15803D",
                "—": "#8A948F", "Cancelled": "#8A948F"}


def sales_filters(page: Page, bar_widgets: list) -> tuple[QComboBox, QCheckBox]:
    """Department filter + 'Mine only' toggle shared by the orders and invoices lists."""
    dept = QComboBox()
    dept.addItem("All departments", None)
    mine = QCheckBox("My sales only")
    mine.setToolTip("Only orders and invoices credited to you")
    # Sales staff start on their own work; managers start on everything.
    sells = page.ctx.can(Perm.CREATE_SALES_ORDERS)
    mine.setChecked(sells and not page.ctx.can(Perm.VIEW_ALL_SALES))
    mine.setVisible(sells)
    depts = run_service(page, lambda s: [(d.name, d.id) for d in sales.list_departments(s)]) or []
    for name, did in depts:
        dept.addItem(name, did)
    dept.currentIndexChanged.connect(lambda _i: page.refresh())
    mine.toggled.connect(lambda _c: page.refresh())
    bar_widgets += [dept, mine]
    return dept, mine


class DiscountBox(QFrame):
    """Extra discount on the whole order or invoice: none, a percentage or a fixed amount,
    with a reason (pick one of the usual ones or type your own)."""
    changed = Signal()

    def __init__(self, ctx, kind: str = NO_EXTRA, value=0, reason: str = ""):
        super().__init__()
        self.ctx = ctx
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.kind = QComboBox()
        self.kind.addItem("No extra discount", NO_EXTRA)
        self.kind.addItem("Percentage off the total", EXTRA_PCT)
        self.kind.addItem(f"Fixed amount off ({ctx.currency})", EXTRA_AMOUNT)
        self.value = QDoubleSpinBox()
        self.value.setGroupSeparatorShown(True)
        self.value.setMinimumWidth(130)
        self.reason = QComboBox()
        self.reason.setEditable(True)
        self.reason.addItem("")
        self.reason.addItems(DISCOUNT_REASONS)
        self.reason.lineEdit().setPlaceholderText("Reason (choose or type)")
        self.reason.setMinimumWidth(260)
        lay.addWidget(self.kind)
        lay.addWidget(self.value)
        lay.addWidget(QLabel("Reason"))
        lay.addWidget(self.reason, 1)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.value.valueChanged.connect(lambda _v: self.changed.emit())
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind or NO_EXTRA)))
        self._kind_changed()
        self.value.setValue(float(value or 0))
        self.reason.setCurrentText(reason or "")

    def _kind_changed(self):
        k = self.kind.currentData()
        self.value.setEnabled(bool(k))
        if k == EXTRA_PCT:
            self.value.setDecimals(2)
            self.value.setRange(0, 100)
            self.value.setSuffix(" %")
        else:
            self.value.setDecimals(self.ctx.decimals)
            self.value.setRange(0, 1e12)
            self.value.setSuffix("")
        if not k:
            self.value.setValue(0)
        self.changed.emit()

    def values(self) -> tuple[str, Decimal, str]:
        k = self.kind.currentData()
        v = Decimal(str(round(self.value.value(), 2))) if k else Decimal(0)
        return (k if v else NO_EXTRA), v, self.reason.currentText().strip()


def totals_text(ctx, t) -> str:
    """'Gross − discounts = Net + Tax = Total' line under an order or invoice."""
    m = ctx.money
    disc = t.discount + t.extra
    parts = []
    if disc:
        parts.append(f"Gross {m(t.gross)} &nbsp;−&nbsp; Discounts {m(disc)} &nbsp;=&nbsp; ")
    parts.append(f"Net {m(t.net)} &nbsp;+&nbsp; Tax {m(t.tax)} &nbsp;=&nbsp; "
                 f"<b>Total {m(t.total)} {ctx.currency}</b>")
    return "".join(parts)


class SalesOrderDialog(QDialog):
    """Customer order form. With ``quick=True`` it becomes the 'New invoice' form: the
    same fields plus invoice date and bill-to, and saving issues the invoice at once."""

    def __init__(self, page: Page, order_id: int | None, quick: bool = False):
        super().__init__(page)
        self.ctx, self.order_id, self.quick = page.ctx, order_id, quick
        self.invoice: tuple[int, str] | None = None
        self.setWindowTitle("New invoice" if quick else
                            "Edit customer order" if order_id else "New customer order")
        self.resize(1160, 880 if quick else 800)
        data = run_service(self, self._load)
        if data is None:
            return
        customers, warehouses, self.products, order, depts, people = data
        self.customer_info = {cid: info for _t, cid, info in customers}
        lay = QVBoxLayout(self)
        if quick:
            intro = QLabel(f"Billed from <b>{self.ctx.company_name}</b>. Stock is taken from the chosen "
                           "warehouse first-expiry-first-out and deducted when you issue the invoice.")
            intro.setObjectName("Hint")
            intro.setWordWrap(True)
            lay.addWidget(intro)
        form = QFormLayout()
        self.customer = SearchCombo([(t, cid) for t, cid, _a in customers], "Type to search customers...")
        self.warehouse = QComboBox()
        for text, wid in warehouses:
            self.warehouse.addItem(text, wid)
        self.department = QComboBox()
        if len(depts) != 1:
            self.department.addItem("Choose department...", None)
        for name, did in depts:
            self.department.addItem(name, did)
        self.salesperson = QComboBox()
        if self.ctx.can(Perm.VIEW_ALL_SALES):
            for name, uid in people:
                self.salesperson.addItem(name, uid)
            if self.salesperson.findData(self.ctx.user.id) < 0:
                self.salesperson.insertItem(0, self.ctx.user.full_name, self.ctx.user.id)
        else:
            self.salesperson.addItem(self.ctx.user.full_name, self.ctx.user.id)
            self.salesperson.setEnabled(False)
            self.salesperson.setToolTip("Sales are always recorded under your own name")
        self.salesperson.setCurrentIndex(max(0, self.salesperson.findData(self.ctx.user.id)))
        self.ref = QLineEdit(order["customer_ref"] if order else "")
        self.ref.setPlaceholderText("Customer's own PO / reference number")
        self.address = QPlainTextEdit(order["delivery_address"] if order else "")
        self.address.setFixedHeight(50)
        self.address.setPlaceholderText("Leave blank to use the customer's delivery address")
        self.notes = QPlainTextEdit(order["notes"] if order else "")
        self.notes.setMinimumHeight(96)
        self.notes.setMaximumHeight(150)
        self.notes.setPlaceholderText("Anything the team should know: delivery instructions, "
                                      "who to call, special packing, agreed terms..."
                                      + (" Printed on the invoice." if quick else ""))
        form.addRow("Department *", self.department)
        form.addRow("Customer *", self.customer)
        if quick:
            self.bill_name = QLineEdit()
            self.bill_name.setPlaceholderText("Name printed on the invoice")
            self.bill_addr = QPlainTextEdit()
            self.bill_addr.setFixedHeight(50)
            self.issue_date = date_edit()
            self.issue_date.setMaximumDate(self.issue_date.date())
            form.addRow("Bill to name", self.bill_name)
            form.addRow("Bill to address", self.bill_addr)
            self.customer.currentIndexChanged.connect(lambda _i: self._fill_bill_to())
        form.addRow("Ship from warehouse *", self.warehouse)
        form.addRow("Salesperson", self.salesperson)
        if quick:
            form.addRow("Invoice date", self.issue_date)
        form.addRow("Customer reference", self.ref)
        form.addRow("Delivery address", self.address)
        # Right-hand column: a roomy note and the order's files.
        side = QVBoxLayout()
        side.setSpacing(6)
        note_title = QLabel("Note")
        note_title.setObjectName("SectionTitle")
        side.addWidget(note_title)
        side.addWidget(self.notes, 3)
        self.files = None
        if ATTACHMENTS_ENABLED:
            files_title = QLabel("Attachments")
            files_title.setObjectName("SectionTitle")
            files_title.setToolTip("PDF, pictures, Word or Excel, up to 10 MB each. Stored in the "
                                   "database so everyone sees them.")
            side.addWidget(files_title)
            self.files = AttachmentsPanel(self.ctx, self.order_id)
            side.addWidget(self.files, 2)
        left = QVBoxLayout()
        left.addLayout(form)
        left.addStretch(1)
        top = QHBoxLayout()
        top.setSpacing(18)
        top.addLayout(left, 3)
        top.addLayout(side, 2)
        lay.addLayout(top)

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
        hint = QLabel(("'Available' excludes expired and already-reserved stock." if quick else
                       "Stock is reserved batch-by-batch (first expiry, first out) when a manager "
                       "approves the order. 'Available' excludes expired and already-reserved stock.")
                      + " Disc % is a discount on one line; 100% gives that line free of charge "
                        "(bonus goods, printed as FOC).")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.discount = DiscountBox(self.ctx, *(order["discount"] if order else (NO_EXTRA, 0, "")))
        self.discount.changed.connect(self._total)
        dl = QFormLayout()
        dl.addRow("Extra discount on the whole " + ("invoice" if quick else "order"), self.discount)
        lay.addLayout(dl)

        if order:
            self.customer.set_value(order["customer_id"])
            self.warehouse.setCurrentIndex(self.warehouse.findData(order["warehouse_id"]))
            if order["department_id"] is not None:
                self.department.setCurrentIndex(max(0, self.department.findData(order["department_id"])))
            i = self.salesperson.findData(order["salesperson_id"])
            if i < 0 and order["salesperson_id"] is not None:
                self.salesperson.addItem(order["salesperson_name"], order["salesperson_id"])
                i = self.salesperson.count() - 1
            if i >= 0:
                self.salesperson.setCurrentIndex(i)
            for pid, qty, price, disc in order["lines"]:
                r = self.lines.add_row({"Product": pid, "Quantity": qty, "Unit price": price,
                                        "Disc %": disc})
                self._fill_info(r, pid)
        else:
            self.lines.add_row()
        self.warehouse.currentIndexChanged.connect(lambda _i: self._refresh_availability())
        self.lines.recalc_all()

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Issue invoice" if quick else "Save as draft")
        bb.button(QDialogButtonBox.Save).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _load(self, s):
        custs = [(f"{c.code} - {c.name}", c.id, (c.name, c.billing_address))
                 for c in catalog.list_customers(s, self.ctx.user)]
        depts = [(d.name, d.id) for d in sales.list_departments(s)]
        people = [(u.full_name, u.id) for u in sales.list_salespeople(s)]
        whs = [(w.label, w.id) for w in catalog.list_warehouses(s)]
        prods = _products(s, self.ctx.user)
        order = None
        if self.order_id:
            o = s.get(SalesOrder, self.order_id)
            order = {"customer_id": o.customer_id, "warehouse_id": o.warehouse_id,
                     "customer_ref": o.customer_ref, "delivery_address": o.delivery_address,
                     "notes": o.notes, "department_id": o.department_id,
                     "salesperson_id": o.salesperson_id,
                     "salesperson_name": o.salesperson.full_name if o.salesperson else "",
                     "discount": (o.extra_discount_type, o.extra_discount_value, o.discount_reason),
                     "lines": [(l.product_id, l.quantity, l.unit_price, l.discount_pct) for l in o.lines]}
        return custs, whs, prods, order, depts, people

    def _fill_bill_to(self):
        info = self.customer_info.get(self.customer.value())
        if info:
            self.bill_name.setText(info[0])
            self.bill_addr.setPlainText(info[1] or "")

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
        rows = []
        for v in self.lines.all_values():
            p = self.products.get(v.get("Product"))
            if p is None:
                continue
            price = v.get("Unit price") if self.can_price else p.price
            rows.append((v.get("Quantity") or 0, Decimal(price or 0), v.get("Disc %") or Decimal(0), p.tax))
        if not hasattr(self, "discount"):
            return
        kind, value, _r = self.discount.values()
        try:
            amts = price_lines(rows, kind, value, self.ctx.decimals)
        except Exception as exc:  # noqa: BLE001 - e.g. discount larger than the order
            self.lines.total_label.setText(f"<span style='color:#B91C1C'>{exc}</span>")
            return
        self.lines.total_label.setText(totals_text(self.ctx, sum_amounts(amts)))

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
        if (self.customer.value() is None or self.warehouse.currentData() is None
                or self.department.currentData() is None):
            QMessageBox.warning(self, "Missing information",
                                "Choose a department, a customer and a warehouse.")
            return
        lines = [sales.SOLineInput(v["Product"], v["Quantity"], v["Disc %"],
                                   v["Unit price"] if self.can_price else None)
                 for v in self.lines.all_values() if v["Product"] is not None]
        kind, value, reason = self.discount.values()
        common = dict(customer_id=self.customer.value(), warehouse_id=self.warehouse.currentData(),
                      lines=lines, customer_ref=self.ref.text(), extra_discount_type=kind,
                      extra_discount_value=value, discount_reason=reason,
                      delivery_address=self.address.toPlainText(),
                      department_id=self.department.currentData(),
                      salesperson_id=self.salesperson.currentData())
        if self.quick:
            if not confirm(self, "Issue invoice", "Issue this invoice now? Stock will be deducted "
                           "from the warehouse and the invoice number assigned."):
                return
            res = run_service(self, lambda s: (lambda i: (i.id, i.number, i.order_id))(invoicing.quick_invoice(
                s, self.ctx.user, issue_date=date_value(self.issue_date),
                notes=self.notes.toPlainText(), bill_to_name=self.bill_name.text(),
                bill_to_address=self.bill_addr.toPlainText(), **common)))
            if res:
                self.invoice = res[:2]
                if self.files:
                    self.files.save_pending(res[2])
                self.accept()
            return
        res = run_service(self, lambda s: sales.save_order(
            s, self.ctx.user, notes=self.notes.toPlainText(), order_id=self.order_id, **common).id)
        if res:
            if self.files:
                self.files.save_pending(res)
            self.accept()


class CreateInvoiceDialog(QDialog):
    """Invoice a dispatched order: choose the date and confirm (or agree) a discount."""

    def __init__(self, page: Page, order_id: int):
        super().__init__(page)
        self.ctx, self.order_id = page.ctx, order_id
        self.invoice: tuple[int, str] | None = None

        def load(s):
            o = s.get(SalesOrder, order_id)
            lines = [(a.quantity if a else l.quantity, l.unit_price, l.discount_pct, l.tax_rate)
                     for l in o.lines for a in (l.allocations or [None])]
            return (o.number, o.customer.name, lines,
                    (o.extra_discount_type, o.extra_discount_value, o.discount_reason))
        data = run_service(self, load)
        if data is None:
            return
        number, customer, self.rows, disc = data
        self.setWindowTitle(f"Create invoice - {number}")
        self.resize(760, 300)
        form = QFormLayout(self)
        form.addRow("Order", QLabel(f"<b>{number}</b> &nbsp; {customer}"))
        self.issue_date = date_edit()
        self.issue_date.setMaximumDate(self.issue_date.date())
        form.addRow("Invoice date", self.issue_date)
        self.discount = DiscountBox(self.ctx, *disc)
        self.discount.changed.connect(self._total)
        form.addRow("Extra discount", self.discount)
        hint = QLabel("Any discount agreed with the customer when invoicing (for example for prompt "
                      "payment) can be entered here. Line discounts were set on the order.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        form.addRow(hint)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Printed on the invoice")
        form.addRow("Notes", self.notes)
        self.total = QLabel()
        form.addRow(self.total)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Create invoice")
        bb.button(QDialogButtonBox.Save).setObjectName("Primary")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self._total()

    def _total(self):
        kind, value, _r = self.discount.values()
        try:
            t = sum_amounts(price_lines(self.rows, kind, value, self.ctx.decimals))
        except Exception as exc:  # noqa: BLE001
            self.total.setText(f"<span style='color:#B91C1C'>{exc}</span>")
            return
        self.total.setText(totals_text(self.ctx, t))

    def _save(self):
        kind, value, reason = self.discount.values()
        res = run_service(self, lambda s: (lambda i: (i.id, i.number))(invoicing.create_invoice(
            s, self.ctx.user, self.order_id, issue_date=date_value(self.issue_date),
            notes=self.notes.text(), extra_discount_type=kind, extra_discount_value=value,
            discount_reason=reason)))
        if res:
            self.invoice = res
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
        self.invoice_btn = QPushButton("Invoice")
        self.invoice_btn.setToolTip("Dispatched order: create its invoice. Invoiced order: open its invoice.")
        self.view_btn = QPushButton("View / pick list")
        self.cancel_btn = QPushButton("Cancel order")
        self.cancel_btn.setObjectName("Danger")
        for b, perm in [(self.new_btn, Perm.CREATE_SALES_ORDERS), (self.edit_btn, Perm.CREATE_SALES_ORDERS),
                        (self.approve_btn, Perm.APPROVE_SALES_ORDERS), (self.pick_btn, Perm.PICK_DISPATCH),
                        (self.dispatch_btn, Perm.PICK_DISPATCH), (self.invoice_btn, Perm.VIEW_INVOICES),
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
        filters = [self.search, self.status]
        self.dept_filter, self.mine = sales_filters(self, filters)
        self.show_money = ctx.can(Perm.VIEW_PRICES)
        cols = [Column("Order No."), Column("Date"), Column("Customer", stretch=True),
                Column("Reference"), Column("Dept"), Column("Salesperson"), Column("From"),
                Column("Lines", True)]
        if self.show_money:
            cols.append(Column(f"Total ({ctx.currency})", True))
        self.show_invoice = ctx.can(Perm.VIEW_INVOICES)
        if self.show_invoice:
            cols += [Column("Invoice"), Column("Paid")]
        if ATTACHMENTS_ENABLED:
            cols.append(Column("Files", True))
        cols.append(Column("Status"))
        self.table = DataTable(cols)
        self.table.activated_id.connect(self._view)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        names = [c.title for c in cols]
        sort_opts = [("Newest first", names.index("Order No."), True),
                     ("Oldest first", names.index("Order No."), False),
                     ("Customer A-Z", names.index("Customer"), False),
                     ("Status", names.index("Status"), False)]
        if self.show_money:
            sort_opts.insert(3, ("Largest total", names.index(f"Total ({ctx.currency})"), True))
        if self.show_invoice:
            sort_opts.append(("Payment", names.index("Paid"), False))
        self.sort = self.sort_box(self.table, sort_opts)
        filters.append(self.sort)
        self.toolbar(*filters)
        self.toolbar(self.new_btn, self.edit_btn, self.approve_btn, self.pick_btn, self.dispatch_btn,
                     self.invoice_btn, self.view_btn, self.cancel_btn, stretch_at=7)
        self.layout_.addWidget(self.table)
        self.limit_hint = self.limit_label()
        self._status: dict[int, str] = {}
        self._creator: dict[int, int | None] = {}
        self._invoice_id: dict[int, int | None] = {}

    def refresh(self):
        def load(s):
            out = []
            dec = self.ctx.decimals
            on = _today()
            for o in sales.list_orders(
                    s, self.ctx.user, self.status.currentData(), self.search.text(),
                    department_id=self.dept_filter.currentData(),
                    salesperson_id=self.ctx.user.id if self.mine.isChecked() else None):
                cells = [o.number, o.order_date, o.customer.name, o.customer_ref,
                         o.department.code if o.department else "",
                         o.salesperson.full_name if o.salesperson else "", o.warehouse.code,
                         len(o.lines)]
                if self.show_money:
                    t = sales.order_totals(o, dec).total
                    cells.append((self.ctx.money(t), t))
                if self.show_invoice:
                    paid = sales.payment_label(o, on)
                    cells += [o.invoice.number if o.invoice else "", (paid, PAID_ORDER.get(paid, 9))]
                if ATTACHMENTS_ENABLED:
                    n = len(o.attachments)
                    cells.append((f"📎 {n}" if n else "", n))
                cells.append(o.status)
                out.append((o.id, cells, o.status, o.created_by_id, o.invoice.id if o.invoice else None))
            return out
        rows = run_service(self, load)
        if rows is None:
            return
        self._status = {r[0]: r[2] for r in rows}
        self._creator = {r[0]: r[3] for r in rows}
        self._invoice_id = {r[0]: r[4] for r in rows}
        self.table.set_rows([(r[0], r[1]) for r in rows], status_col=self.table.columnCount() - 1)
        if self.show_invoice:              # payment is scanned with the status: keep it beside it
            hdr = self.table.horizontalHeader()
            col = [c.title for c in self.table.columns].index("Paid")
            if hdr.visualIndex(col) != 2:
                hdr.moveSection(hdr.visualIndex(col), 2)
            from PySide6.QtGui import QBrush, QColor
            for r in range(self.table.rowCount()):
                item = self.table.item(r, col)
                if item is not None and item.text() in PAID_COLOURS:
                    item.setForeground(QBrush(QColor(PAID_COLOURS[item.text()])))
        self.show_limit(self.limit_hint, len(rows), sales.LIST_LIMIT)
        self._update_buttons()

    def _update_buttons(self):
        oid = self.table.selected_id()
        st = self._status.get(oid)
        mine = self._creator.get(oid) == self.ctx.user.id or self.ctx.can(Perm.APPROVE_SALES_ORDERS)
        self.edit_btn.setEnabled(st == SOStatus.DRAFT and mine)
        self.approve_btn.setEnabled(st == SOStatus.DRAFT)
        self.pick_btn.setEnabled(st == SOStatus.APPROVED)
        self.dispatch_btn.setEnabled(st == SOStatus.PICKED)
        can_create = self.ctx.can(Perm.CREATE_INVOICES)
        self.invoice_btn.setEnabled((st == SOStatus.DISPATCHED and can_create)
                                    or self._invoice_id.get(oid) is not None)
        self.invoice_btn.setText("View invoice" if self._invoice_id.get(oid)
                                 else "Create invoice" if st == SOStatus.DISPATCHED and can_create
                                 else "Invoice")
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
        if not oid:
            return
        from .invoices import InvoiceView, open_invoice_pdf
        inv_id = self._invoice_id.get(oid)
        if inv_id:
            InvoiceView(self, self.ctx, inv_id).exec()
            return
        dlg = CreateInvoiceDialog(self, oid)
        if dlg.layout() is None or not dlg.exec() or not dlg.invoice:
            return
        self.ctx.data_changed()
        inv_id, number = dlg.invoice
        if confirm(self, "Invoice created", f"Invoice {number} created. Open the PDF now?"):
            open_invoice_pdf(self, self.ctx, inv_id)

    def _view(self, oid):
        if not oid:
            return
        money = self.show_money

        def load(s):
            o = s.get(SalesOrder, oid)
            who = lambda u: u.full_name if u else "-"
            head = (f"<h3>{o.number} <span style='color:#5F6B66'>({o.status.title()})</span></h3>"
                    f"<b>Customer:</b> {o.customer.name} &nbsp; <b>Ref:</b> {o.customer_ref or '-'}<br>"
                    f"<b>Ship from:</b> {o.warehouse.name}<br>"
                    f"<b>Department:</b> {o.department.name if o.department else '-'} &nbsp; "
                    f"<b>Salesperson:</b> {who(o.salesperson)}<br>"
                    f"<b>Deliver to:</b> {' '.join(o.delivery_address.split()) or '-'}<br>"
                    f"<b>Created:</b> {fmt_date(o.created_at)} by {who(o.created_by)} &nbsp; "
                    f"<b>Approved:</b> {fmt_date(o.approved_at) or '-'} {who(o.approved_by) if o.approved_by else ''}<br>"
                    f"<b>Picked:</b> {fmt_date(o.picked_at) or '-'} {who(o.picked_by) if o.picked_by else ''} &nbsp; "
                    f"<b>Dispatched:</b> {fmt_date(o.dispatched_at) or '-'} {who(o.dispatched_by) if o.dispatched_by else ''}"
                    + (f"<br><b>Invoice:</b> {o.invoice.number}" if o.invoice else ""))
            note = o.notes or ""
            rows = []
            n = 0
            for l in o.lines:
                allocs = l.allocations or [None]
                for a in allocs:
                    n += 1
                    line_of[n] = l.id
                    b = a.stock_level.batch if a else None
                    cells = [l.product.sku, l.product.display_name, b.batch_no if b else "(not yet allocated)",
                             b.expiry_date if b else "", a.quantity if a else l.quantity, l.product.unit]
                    if money:
                        am = line_amounts(a.quantity if a else l.quantity, l.unit_price, l.discount_pct,
                                          l.tax_rate, self.ctx.decimals)
                        cells += [(self.ctx.money(l.unit_price), l.unit_price), fmt_rate(l.discount_pct),
                                  (self.ctx.money(am.net), am.net)]
                    rows.append((n, cells))
            return head, rows, note, o.status
        line_of: dict[int, int] = {}
        data = run_service(self, load)
        if not data:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Customer order")
        dlg.resize(1080, 680)
        lay = QVBoxLayout(dlg)
        lab = QLabel(data[0])
        lab.setWordWrap(True)
        lab.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        top = QHBoxLayout()
        top.setSpacing(18)
        top.addWidget(lab, 3)
        side = QVBoxLayout()
        note_title = QLabel("Note")
        note_title.setObjectName("SectionTitle")
        side.addWidget(note_title)
        note = QPlainTextEdit(data[2])
        note.setReadOnly(True)
        note.setPlaceholderText("No note")
        note.setMinimumHeight(70)
        note.setMaximumHeight(130)
        side.addWidget(note, 1)
        if ATTACHMENTS_ENABLED:
            files_title = QLabel("Attachments")
            files_title.setObjectName("SectionTitle")
            side.addWidget(files_title)
            side.addWidget(AttachmentsPanel(self.ctx, oid), 1)
        top.addLayout(side, 2)
        lay.addLayout(top)
        lay.addWidget(QLabel("<b>Pick list</b> (batches reserved first-expiry-first-out; an approved "
                             "order's batches can be changed before it is marked picked):"))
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
        bar = QHBoxLayout()
        bar.addWidget(export)
        if data[3] == SOStatus.APPROVED and self.ctx.can(Perm.PICK_DISPATCH):
            change = QPushButton("Change batches...")
            change.setToolTip("Pick other batches for the selected product than the ones reserved")

            def change_batches():
                line_id = line_of.get(t.selected_id())
                if line_id is None:
                    QMessageBox.information(dlg, "Change batches", "Select a product line in the pick list first.")
                    return
                if BatchPickDialog(dlg, self.ctx, line_id).exec():
                    self.ctx.data_changed()
                    dlg.accept()
                    self._view(oid)
            change.clicked.connect(change_batches)
            bar.addWidget(change)
        bar.addStretch(1)
        bar.addWidget(close)
        lay.addLayout(bar)
        dlg.exec()
        self.refresh()                    # the Files count may have changed


class BatchPickDialog(QDialog):
    """Choose by hand which batches an approved order line is picked from."""

    def __init__(self, parent, ctx, line_id: int):
        super().__init__(parent)
        self.ctx, self.line_id = ctx, line_id
        res = run_service(parent, lambda s: (lambda lc: (
            lc[0].product.display_name, lc[0].quantity, lc[0].product.unit, lc[1]))(
                sales.batch_choices(s, ctx.user, line_id)))
        if not res:
            return
        name, self.need, unit, choices = res
        self.setWindowTitle("Change batches")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{name}</b>: pick {self.need:,} {unit} in total."))
        self.table = QTableWidget(len(choices), 4)
        self.table.setHorizontalHeaderLabels(["Batch", "Expiry", "Free", "Take"])
        self.table.verticalHeader().setVisible(False)
        self.spins: list[tuple[int, QSpinBox]] = []
        for r, c in enumerate(choices):
            for col, text in enumerate([c.batch_no, fmt_date(c.expiry_date), f"{c.free:,}"]):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r, col, item)
            spin = QSpinBox()
            spin.setRange(0, c.free)
            spin.setValue(c.current)
            spin.valueChanged.connect(self._update)
            self.table.setCellWidget(r, 3, spin)
            self.spins.append((c.stock_level_id, spin))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.resizeColumnsToContents()
        lay.addWidget(self.table)
        self.total = QLabel()
        lay.addWidget(self.total)
        hint = QLabel("Batches are listed soonest expiry first. Expired and short-dated batches are not shown.")
        hint.setObjectName("Hint")
        lay.addWidget(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        self.save_btn = bb.button(QDialogButtonBox.Save)
        lay.addWidget(bb)
        self.resize(560, 380)
        self._update()

    def _update(self):
        got = sum(sp.value() for _k, sp in self.spins)
        ok = got == self.need
        self.total.setText(f"Selected {got:,} of {self.need:,}" + ("" if ok else " (must match)"))
        self.total.setStyleSheet("" if ok else "color:#B91C1C;")
        self.save_btn.setEnabled(ok)

    def _save(self):
        picks = {k: sp.value() for k, sp in self.spins if sp.value()}
        if run_service(self, lambda s: sales.change_batches(s, self.ctx.user, self.line_id, picks).id):
            self.accept()
