"""Reports: stock summary, low stock, expiry, receivables, sales."""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from ...security import Perm
from ...services import inventory, reports
from ...services.common import today
from ..widgets import Column, DataTable, Page, date_edit, date_value, expiry_colour, run_service


class _Tab(QWidget):
    def __init__(self, page: "ReportsPage", name: str):
        super().__init__()
        self.page, self.ctx, self.name = page, page.ctx, name
        self.lay = QVBoxLayout(self)
        self.bar = QHBoxLayout()
        self.lay.addLayout(self.bar)
        self.table: DataTable | None = None
        self.note = QLabel()
        self.note.setObjectName("Hint")

    def finish_bar(self):
        self.bar.addStretch(1)
        export = QPushButton("Export CSV")
        export.clicked.connect(lambda: self.table and self.table.export_csv(
            self, f"{self.name.lower().replace(' ', '_')}_{today():%Y%m%d}.csv"))
        self.bar.addWidget(export)

    def set_table(self, cols):
        if self.table is not None:
            self.lay.removeWidget(self.table)
            self.table.deleteLater()
        self.table = DataTable(cols)
        self.lay.insertWidget(1, self.table)
        self.lay.addWidget(self.note)
        return self.table


class StockSummaryTab(_Tab):
    def __init__(self, page):
        super().__init__(page, "Stock summary")
        self.bar.addWidget(QLabel("On-hand quantity per warehouse, with reorder warnings."))
        self.finish_bar()

    def refresh(self):
        data = run_service(self, reports.stock_summary, self.ctx.user)
        if data is None:
            return
        whs, rows = data
        show_val = self.ctx.can(Perm.VIEW_COSTS)
        cols = [Column("SKU"), Column("Product", stretch=True), Column("Unit")]
        cols += [Column(w, True) for w in whs]
        cols += [Column("Total", True), Column("Reserved", True), Column("On hold", True),
                 Column("Sellable", True), Column("Reorder at", True)]
        if show_val:
            cols.append(Column(f"Value at cost ({self.ctx.currency})", True))
        t = self.set_table(cols)
        out = []
        low = set()
        for r in rows:
            cells = [r.sku, r.name, r.unit] + [r.by_warehouse.get(w, 0) for w in whs]
            cells += [r.on_hand, r.reserved, r.held, r.sellable, r.reorder_level]
            if show_val:
                cells.append((self.ctx.money(r.value), r.value))
            if r.reorder_level and r.sellable <= r.reorder_level:
                low.add(r.product_id)
            out.append((r.product_id, cells))
        t.set_rows(out, row_colour=lambda pid: "#FFF4D6" if pid in low else None)
        total_val = sum((r.value for r in rows), 0)
        self.note.setText(f"{len(low)} product(s) at or below reorder level (highlighted). "
                          "Sellable leaves out reserved, on-hold, expired and short-dated stock."
                          + (f"  Total stock value: {self.ctx.money(total_val)} {self.ctx.currency}"
                             if show_val else ""))


class ExpiryTab(_Tab):
    def __init__(self, page):
        super().__init__(page, "Expiry report")
        self.bar.addWidget(QLabel("Batches expiring within"))
        self.days = QSpinBox()
        self.days.setRange(0, 1095)
        self.days.setSuffix(" days")
        self.days.setValue(page.ctx.expiry_warning_days)
        self.days.valueChanged.connect(lambda _v: self.refresh())
        self.bar.addWidget(self.days)
        self.bar.addWidget(QLabel("(includes already-expired stock)"))
        self.finish_bar()

    def refresh(self):
        rows = run_service(self, lambda s: inventory.list_stock(
            s, self.ctx.user, expiring_within_days=self.days.value()))
        if rows is None:
            return
        show_val = self.ctx.can(Perm.VIEW_COSTS)
        cols = [Column("Expiry"), Column("Days left", True), Column("SKU"), Column("Product", stretch=True),
                Column("Batch"), Column("Warehouse"), Column("On hand", True), Column("Reserved", True)]
        if show_val:
            cols.append(Column(f"Value at cost ({self.ctx.currency})", True))
        t = self.set_table(cols)
        rows.sort(key=lambda r: r.expiry_date)
        data, colours = [], {}
        for r in rows:
            d = r.days_to_expiry()
            cells = [r.expiry_date, (str(d) if d > 0 else "EXPIRED", d), r.sku, r.product, r.batch_no,
                     r.warehouse, r.quantity, r.reserved]
            if show_val:
                v = r.unit_cost * r.quantity
                cells.append((self.ctx.money(v), v))
            data.append((r.stock_level_id, cells))
            colours[r.stock_level_id] = expiry_colour(r.expiry_date, self.ctx.expiry_warning_days)
        t.set_rows(data, row_colour=colours.get)
        self.note.setText(f"{len(rows)} batch line(s). Expired stock cannot be allocated to orders; "
                          "write it off from the Stock page with reason 'Expired - written off'.")


class ReceivablesTab(_Tab):
    def __init__(self, page):
        super().__init__(page, "Aged receivables")
        self.bar.addWidget(QLabel("Outstanding customer balances by days overdue."))
        self.finish_bar()

    def refresh(self):
        rows = run_service(self, reports.aged_receivables, self.ctx.user)
        if rows is None:
            return
        cur = self.ctx.currency
        t = self.set_table([Column("Customer", stretch=True), Column("Invoices", True),
                            Column("Not yet due", True), Column("1-30 days", True),
                            Column("31-60 days", True), Column("61-90 days", True),
                            Column("90+ days", True), Column(f"Total ({cur})", True)])
        m = self.ctx.money
        t.set_rows([(r.customer_id, [r.customer, r.invoices, (m(r.current), r.current),
                                     (m(r.d1_30), r.d1_30), (m(r.d31_60), r.d31_60),
                                     (m(r.d61_90), r.d61_90), (m(r.d90_plus), r.d90_plus),
                                     (m(r.total), r.total)]) for r in rows])
        self.note.setText(f"Total outstanding: {m(sum((r.total for r in rows), 0))} {cur}")


class SalesTab(_Tab):
    def __init__(self, page):
        super().__init__(page, "Sales")
        self.group = QComboBox()
        self.group.addItem("By product", "product")
        self.group.addItem("By customer", "customer")
        if self.ctx.can(Perm.VIEW_ALL_SALES):
            self.group.addItem("By salesperson", "salesperson")
        self.group.addItem("By department", "department")
        t = today()
        self.start = date_edit(t.replace(day=1))
        self.end = date_edit(t)
        go = QPushButton("Run")
        go.clicked.connect(self.refresh)
        self.group.currentIndexChanged.connect(lambda _i: self.refresh())
        widgets = [QLabel("Invoiced from"), self.start, QLabel("to"), self.end, self.group]
        if not self.ctx.can(Perm.VIEW_ALL_SALES):
            mine = QLabel("Your own sales only")
            mine.setObjectName("Hint")
            widgets.append(mine)
        for w in widgets + [go]:
            self.bar.addWidget(w)
        self.finish_bar()

    def refresh(self):
        start, end = date_value(self.start), date_value(self.end)
        rows = run_service(self, reports.sales_by, self.ctx.user, start, end, self.group.currentData())
        if rows is None:
            return
        m, cur = self.ctx.money, self.ctx.currency
        t = self.set_table([Column("Code"), Column("Name", stretch=True), Column("Qty", True),
                            Column(f"Net ({cur})", True), Column("Tax", True), Column(f"Total ({cur})", True)])
        t.set_rows([(i, [r.key, r.name, r.quantity, (m(r.net), r.net), (m(r.tax), r.tax),
                         (m(r.total), r.total)]) for i, r in enumerate(rows)])
        self.note.setText(f"{start:%d %b %Y} to {end:%d %b %Y}: total invoiced "
                          f"{m(sum((r.total for r in rows), 0))} {cur}")


class ReportsPage(Page):
    title = "Reports"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.tabs = QTabWidget()
        self._tabs = []
        if ctx.can(Perm.VIEW_STOCK_REPORTS):
            self._tabs += [StockSummaryTab(self), ExpiryTab(self)]
        if ctx.can(Perm.VIEW_FINANCIAL_REPORTS):
            self._tabs.append(ReceivablesTab(self))
        if ctx.can(Perm.VIEW_SALES_PERFORMANCE):
            self._tabs.append(SalesTab(self))
        for t in self._tabs:
            self.tabs.addTab(t, t.name)
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        self.layout_.addWidget(self.tabs)

    def refresh(self):
        self._tabs[self.tabs.currentIndex()].refresh()

