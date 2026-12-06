"""Drill-down tabs of the EOS Dashboard app.

Each tab lists every salesperson / product / customer / department (or warehouse) on the
left; picking one shows everything about it on the right. Bars in the detail charts open
the entity behind them, so a manager can follow a thread: department -> salesperson ->
customer -> invoice.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from ..security import Perm
from ..services import explore
from ..services.explore import DIM_LABEL, from_row_key, row_key
from .charts import SINGLE, ChartCard, bar_chart
from .pages.dashboard import Tile, _ageing_chart
from .widgets import Column, DataTable, Page, expiry_colour, fmt_date, primary_button, run_service

PLURAL = {"salesperson": "salespeople", "product": "products", "customer": "customers",
          "department": "departments", "warehouse": "warehouses"}
SPLIT_TITLE = {"salesperson": "By salesperson", "product": "Top products", "customer": "Top customers",
               "department": "By department"}
SPLIT_ORDER = {"salesperson": ("product", "customer", "department"),
               "product": ("customer", "salesperson", "department"),
               "customer": ("product", "salesperson", "department"),
               "department": ("salesperson", "product", "customer")}


def _change(pct: float | None, prev) -> tuple[str, float]:
    if pct is None:
        return ("new" if not prev else "–"), -1e9
    return f"{'▲' if pct >= 0 else '▼'} {abs(pct):.0f}%", pct


def _change_note(row, money) -> str:
    pct = row.change_pct
    if pct is None:
        return "No sales in the previous period"
    if pct > 500:
        return f"▲ {row.net / row.prev:,.0f}× previous period ({money(row.prev)})"
    return f"{'▲' if pct >= 0 else '▼'} {abs(pct):.0f}% vs previous period ({money(row.prev)})"


class TableCard(QFrame):
    """A titled card holding a table, with CSV export and room for ``rows`` rows."""

    def __init__(self, title: str, columns: list[Column], hint: str = "", rows: int = 12):
        super().__init__()
        self.setObjectName("Card")
        self.title_text = title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 10)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(0)
        t = QLabel(title)
        t.setStyleSheet("font-weight: 600; font-size: 12pt; color: #0B3D24;")
        self.hint = QLabel(hint)
        self.hint.setObjectName("Hint")
        titles.addWidget(t)
        titles.addWidget(self.hint)
        head.addLayout(titles, 1)
        export = QPushButton("Export CSV")
        export.setProperty("screen_only", True)
        export.clicked.connect(lambda: self.table.export_csv(self, f"{title.lower().replace(' ', '_')}.csv"))
        head.addWidget(export, alignment=Qt.AlignTop)
        lay.addLayout(head)
        self.table = DataTable(columns)
        self.max_rows = rows
        lay.addWidget(self.table)

    def fit(self) -> None:
        n = min(max(self.table.rowCount(), 1), self.max_rows)
        self.table.setFixedHeight(self.table.horizontalHeader().height() + 28 * n + 6)


def _title_block(name: str, info: str, period_line: str) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    n = QLabel(name)
    n.setStyleSheet("font-size: 17pt; font-weight: 600; color: #0B3D24;")
    n.setWordWrap(True)
    lay.addWidget(n)
    for text in (info, period_line):
        if text:
            lab = QLabel(text)
            lab.setObjectName("Hint")
            lab.setWordWrap(True)
            lay.addWidget(lab)
    return w


def _tiles(specs: list[tuple[str, str, str, bool]]) -> QGridLayout:
    grid = QGridLayout()
    grid.setSpacing(10)
    for i, (label, value, note, alert) in enumerate(specs):
        t = Tile(label)
        t.setMinimumHeight(96)
        t.set(value, note, alert)
        grid.addWidget(t, 0, i)
    return grid


class _ExplorerBase(Page):
    """Left: list of entities with search. Right: scrollable detail of the selected one."""

    kind = ""
    columns: list[Column] = []

    def __init__(self, ctx, filters: Callable[[], dict], drill: Callable[[str, object], None]):
        super().__init__(ctx)
        self.filters = filters
        self.drill = drill
        self.title = PLURAL[self.kind].capitalize()
        self.current = None                      # row key of the entity shown on the right
        self._pending = None
        self.layout_.setContentsMargins(12, 10, 12, 10)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("color: #0B3D24;")
        ll.addWidget(self.summary)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(f"Search {PLURAL[self.kind]}...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_rows)
        export = QPushButton("Export CSV")
        export.clicked.connect(lambda: self.table.export_csv(self, f"{PLURAL[self.kind]}.csv"))
        bar.addWidget(self.search, 1)
        bar.addWidget(export)
        ll.addLayout(bar)
        self.table = DataTable(self.columns)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        ll.addWidget(self.table, 1)
        tip = QLabel("Click a row to see its details. Click a column heading to sort.")
        tip.setObjectName("Hint")
        ll.addWidget(tip)
        split.addWidget(left)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        split.addWidget(self.scroll)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([500, 900])
        self.layout_.addWidget(split, 1)
        self.content: QWidget | None = None

    # -- list ------------------------------------------------------------------------
    def _filter_rows(self, text: str = "") -> None:
        text = (text or self.search.text()).strip().lower()
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            self.table.setRowHidden(r, bool(text) and text not in (item.text().lower() if item else ""))

    def _selection_changed(self) -> None:
        key = self.table.selected_id()
        if key is not None and key != self.current:
            self.show_detail(key)

    def refresh(self) -> None:
        self.load_list()
        key = self._pending if self._pending is not None else self.current
        self._pending = None
        if key == "owed":
            self.sort_by(self.owed_col, Qt.DescendingOrder)
            key = None
        if key is None:
            key = self._first_visible()
        if key is not None:
            self.table.blockSignals(True)
            self.table.select_id(key)
            self.table.blockSignals(False)
            self.show_detail(key)
        else:
            self._empty("Nothing to show for this period.")

    def _first_visible(self):
        for r in range(self.table.rowCount()):
            if not self.table.isRowHidden(r):
                return self.table.item(r, 0).data(Qt.UserRole)
        return None

    def sort_by(self, col: int | None, order) -> None:
        if col is not None:
            self.table.sortItems(col, order)
            self.table.horizontalHeader().setSortIndicator(col, order)

    owed_col: int | None = None

    def open(self, arg) -> None:
        """Called by the window when another tab drills into this one."""
        self._pending = arg
        self.current = None

    def _empty(self, text: str) -> None:
        lab = QLabel(text)
        lab.setAlignment(Qt.AlignCenter)
        lab.setObjectName("Hint")
        self.scroll.setWidget(lab)
        self.content = None
        self.current = None

    def _set_content(self, w: QWidget) -> None:
        w.setObjectName("DashContent")
        self.scroll.setWidget(w)
        self.content = w

    def pdf_header(self) -> str:
        return f"{self.ctx.company_name} – {self.title}"

    # -- helpers -----------------------------------------------------------------------
    def money(self, v) -> str:
        return self.ctx.money(v)

    def load_list(self) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    def show_detail(self, key) -> None:  # pragma: no cover - overridden
        raise NotImplementedError


class ExplorerTab(_ExplorerBase):
    """Sales broken down by one dimension: salesperson, product, customer or department."""

    def __init__(self, ctx, kind: str, filters, drill):
        self.kind = kind
        costs = ctx.can(Perm.VIEW_COSTS)
        cols = [Column(DIM_LABEL[kind], width=210), Column("Net sales", True), Column("vs prev.", True),
                Column("Share", True), Column("Invoices", True)]
        if kind == "product":
            cols.insert(4, Column("Units", True))
            cols.append(Column("Customers", True))
        elif kind == "customer":
            cols.append(Column("Products", True))
        else:
            cols.append(Column("Customers", True))
        if costs:
            cols.append(Column("Margin", True))
        if kind != "product":
            self.owed_col = len(cols)
            cols += [Column("Owed", True), Column("Overdue", True)]
        if kind == "customer":
            cols.append(Column("Last sale", True))
        self.columns = cols
        super().__init__(ctx, filters, drill)
        self.data: explore.Breakdown | None = None

    def _args(self):
        f = self.filters()
        return (f["period_key"], f["start"], f["end"], f["department_id"],
                f["salesperson_id"] if self.ctx.can(Perm.VIEW_ALL_SALES) else None)

    def load_list(self) -> None:
        b = run_service(self, explore.breakdown, self.ctx.user, self.kind, *self._args())
        if b is None:
            return
        self.data = b
        m = self.money
        rows = []
        for r in b.rows:
            cells = [r.name, (m(r.net), r.net), _change(r.change_pct, r.prev), (f"{r.share:.0f}%", r.share),
                     (f"{r.invoice_count:,}", r.invoice_count)]
            if self.kind == "product":
                cells.insert(4, (f"{r.qty:,}", r.qty))
                cells.append((f"{len(r.customers):,}", len(r.customers)))
            elif self.kind == "customer":
                cells.append((f"{len(r.products):,}", len(r.products)))
            else:
                cells.append((f"{len(r.customers):,}", len(r.customers)))
            if b.show_costs:
                mp = r.margin_pct
                cells.append((f"{mp:.0f}%" if mp is not None else "–", mp if mp is not None else -1e9))
            if self.kind != "product":
                cells += [(m(r.outstanding) if r.outstanding else "–", r.outstanding or 0),
                          (m(r.overdue) if r.overdue else "–", r.overdue or 0)]
            if self.kind == "customer":
                cells.append((fmt_date(r.last_sale) if r.last_sale else "–",
                              r.last_sale.isoformat() if r.last_sale else ""))
            rows.append((row_key(r.id), cells))
        self.table.set_rows(rows)
        self._filter_rows()
        p, t = b.period, b.total
        self.summary.setText(
            f"<b>{len([r for r in b.rows if r.net])} {PLURAL[self.kind]}</b> with sales · "
            f"{p.label}, {fmt_date(p.start)} – {fmt_date(p.end)}<br>"
            f"Total net sales <b>{m(t.net)} {b.currency}</b> · {_change_note(t, m)}")

    def show_detail(self, key) -> None:
        d = run_service(self, explore.detail, self.ctx.user, self.kind, from_row_key(key), *self._args())
        if d is None:
            return
        self.current = key
        self._set_content(self._build(d))

    def _build(self, d: explore.Detail) -> QWidget:
        m, cur, r, p = self.money, d.currency, d.row, d.period
        full = lambda v: f"{v:,.0f} {cur}"   # noqa: E731
        w = QWidget()
        body = QVBoxLayout(w)
        body.setContentsMargins(4, 0, 4, 8)
        body.setSpacing(12)
        body.addWidget(_title_block(d.name, d.info, f"{p.label}: {fmt_date(p.start)} – {fmt_date(p.end)}"
                                    f" · compared with {fmt_date(p.prev_start)} – {fmt_date(p.prev_end)}"))
        tiles = [(f"Net sales ({cur})", m(r.net), _change_note(r, m), False),
                 ("Invoices", f"{r.invoice_count:,}",
                  f"average {m(r.avg_invoice)} {cur}" if r.invoice_count else "", False)]
        if self.kind == "product":
            tiles.append(("Units sold", f"{r.qty:,}", f"to {len(r.customers)} customer(s)", False))
        elif self.kind == "customer":
            tiles.append(("Products bought", f"{len(r.products):,}", f"{r.qty:,} units", False))
        else:
            tiles.append(("Customers served", f"{len(r.customers):,}", f"{len(r.products)} product(s)", False))
        if d.show_costs and r.margin is not None:
            mp = r.margin_pct
            tiles.append((f"Gross margin ({cur})", m(r.margin), f"{mp:.1f}% of net sales" if mp is not None
                          else "", r.margin < 0))
        if self.kind == "product":
            units = sum(s.qty for s in d.stock)
            val = sum((s.value or 0) for s in d.stock)
            tiles.append(("In stock now", f"{units:,}",
                          f"{len({s.warehouse for s in d.stock})} warehouse(s)"
                          + (f" · {m(val)} {cur} at cost" if d.show_costs else ""), units == 0))
        else:
            tiles.append((f"Owed now ({cur})", m(r.outstanding or 0),
                          f"{m(r.overdue)} overdue" if r.overdue else "Nothing overdue", bool(r.overdue)))
        body.addLayout(_tiles(tiles))

        grid = QGridLayout()
        grid.setSpacing(12)
        # monthly trend, full width
        trend = ChartCard("Net sales by month", min_height=220)
        trend.setFixedHeight(310)
        has = any(d.trend)
        chart, unit = bar_chart(d.months, [("Net sales", d.trend, SINGLE)], money=True, currency=cur,
                                fmt_full=full) if has else (None, "")
        headers = ["Month", f"Net sales ({cur})"] + (["Units"] if self.kind == "product" else [])
        rows = [[mo, f"{v:,.0f}"] + ([f"{q:,}"] if self.kind == "product" else [])
                for mo, v, q in zip(d.months, d.trend, d.trend_qty)]
        trend.set_chart(chart, unit, headers, rows if has else [],
                        subtitle=f"Calendar months (1st to month end), {d.months[0]} – {d.months[-1]} · {unit}"
                        if has else "No sales")
        grid.addWidget(trend, 0, 0, 1, 2)
        cards = []
        for dim in SPLIT_ORDER[self.kind]:
            items = d.splits.get(dim, [])
            if dim == "department" and len(items) < 2:
                continue                                   # one department: nothing to compare
            if dim == "salesperson" and not self.ctx.can(Perm.VIEW_ALL_SALES):
                continue
            cards.append(self._split_card(dim, items[:10], len(items), cur, full, p.label))
        if d.ageing and any(v for _n, v in d.ageing):
            cards.append(self._ageing_card(d, cur, full))
        for i, c in enumerate(cards):
            grid.addWidget(c, 1 + i // 2, i % 2, Qt.AlignTop)
        body.addLayout(grid)

        if self.kind == "product" and d.stock:
            stock = TableCard("Stock on hand", [Column("Warehouse", stretch=True), Column("Batch"),
                                                Column("Expiry"), Column("Units", True)]
                              + ([Column(f"Value ({cur})", True)] if d.show_costs else []),
                              "Earliest expiry first. Amber: expiring soon; red: expired.", rows=10)
            stock.table.set_rows([(i, [s.warehouse, s.batch_no, s.expiry, (f"{s.qty:,}", s.qty)]
                                   + ([(m(s.value), s.value)] if d.show_costs else []))
                                  for i, s in enumerate(d.stock)],
                                 row_colour=lambda i: expiry_colour(d.stock[i].expiry, self.ctx.expiry_warning_days))
            stock.fit()
            body.addWidget(stock)

        # the column for this tab's own entity would repeat the same name on every row
        cols = [("Invoice", Column("Invoice"), lambda i: i.number), ("Date", Column("Date"), lambda i: i.date)]
        if self.kind != "customer":
            cols.append(("customer", Column("Customer", width=190), lambda i: i.customer))
        if self.kind != "salesperson":
            cols.append(("salesperson", Column("Salesperson"), lambda i: i.salesperson))
        if self.kind != "department":
            cols.append(("department", Column("Department"), lambda i: i.department))
        cols += [("net", Column("This product" if self.kind == "product" else f"Net ({cur})", True),
                  lambda i: (m(i.net), i.net)),
                 ("total", Column(f"Total ({cur})", True), lambda i: (m(i.total), i.total)),
                 ("balance", Column("Balance", True), lambda i: (m(i.balance) if i.balance > 0 else "–", i.balance)),
                 ("status", Column("Status"), lambda i: i.status)]
        inv = TableCard(f"Invoices ({len(d.invoices)})" if d.invoices else "Invoices", [c for _k, c, _f in cols],
                        f"{p.label}, newest first. Double-click an invoice to see its lines.", rows=14)
        inv.table.set_rows([(i.id, [f(i) for _k, _c, f in cols]) for i in d.invoices], status_col=len(cols) - 1)
        inv.table.activated_id.connect(lambda inv_id: inv_id and InvoiceDialog(self, inv_id).exec())
        inv.fit()
        body.addWidget(inv)
        body.addStretch(1)
        return w

    def _split_card(self, dim, items, total_count, cur, full, period_label) -> ChartCard:
        more = f" (top 10 of {total_count})" if total_count > 10 else ""
        card = ChartCard(SPLIT_TITLE[dim] + more, min_height=max(120, 30 * len(items) + 40))
        card.setFixedHeight(max(120, 30 * len(items) + 40) + 70)
        shown = list(reversed(items))
        keys = [row_key(k) for k, _n, _v in shown]

        def click(index, _s, _dim=dim, _keys=keys):
            if 0 <= index < len(_keys):
                self.drill(_dim, _keys[index])
        chart, unit = bar_chart([n for _k, n, _v in shown], [("Net sales", [v for *_x, v in shown], SINGLE)],
                                money=True, currency=cur, horizontal=True, fmt_full=full,
                                on_click=click) if items else (None, "")
        card.set_chart(chart, unit, [DIM_LABEL[dim], f"Net sales ({cur})"],
                       [[n, f"{v:,.0f}"] for _k, n, v in items],
                       subtitle=f"{period_label} · {unit} · click a bar to open it" if items else "",
                       clickable=True)
        return card

    def _ageing_card(self, d, cur, full) -> ChartCard:
        card = ChartCard("Money owed, by days overdue", min_height=200)
        card.setFixedHeight(290)
        cats = [n for n, _v in d.ageing]
        vals = [v for _n, v in d.ageing]
        chart, unit = _ageing_chart(cats, vals, cur, 1.0, full)
        card.set_chart(chart, unit, ["Age", f"Amount ({cur})"], [[n, f"{v:,.0f}"] for n, v in d.ageing],
                       subtitle=f"Unpaid balances today · {unit}")
        return card

    def pdf_header(self) -> str:
        name = ""
        if self.content is not None and self.data is not None:
            for r in self.data.rows:
                if row_key(r.id) == self.current:
                    name = f" – {r.name}"
        return f"{self.ctx.company_name} – {DIM_LABEL[self.kind]}{name}"


class WarehouseTab(_ExplorerBase):
    """Stock held in each warehouse: value, products and batches by expiry."""

    kind = "warehouse"

    def __init__(self, ctx, filters, drill):
        self.costs = ctx.can(Perm.VIEW_COSTS)
        self.columns = ([Column("Warehouse", width=230), Column("Products", True), Column("Batches", True),
                         Column("Units", True)]
                        + ([Column("Value at cost", True)] if self.costs else [])
                        + [Column("Expiring soon", True), Column("Expired", True)])
        super().__init__(ctx, filters, drill)
        self.names: dict = {}

    def load_list(self) -> None:
        res = run_service(self, explore.warehouses, self.ctx.user)
        if res is None:
            return
        rows, costs, cur, days = res
        m = self.money
        self.names = {r.id: r.name for r in rows}
        self.table.set_rows([(r.id, [r.name, (f"{r.products:,}", r.products), (f"{r.batches:,}", r.batches),
                                     (f"{r.units:,}", r.units)]
                              + ([(m(r.value), r.value)] if costs else [])
                              + [(f"{r.expiring_batches}", r.expiring_batches),
                                 (f"{r.expired_batches}", r.expired_batches)]) for r in rows])
        self._filter_rows()
        total_units = sum(r.units for r in rows)
        val = f" · <b>{m(sum(r.value for r in rows))} {cur}</b> at cost" if costs else ""
        self.summary.setText(f"<b>{len(rows)} warehouses</b> · stock on hand now<br>"
                             f"{total_units:,} units{val} · expiring soon = within {days} days")

    def show_detail(self, key) -> None:
        d = run_service(self, explore.warehouse_detail, self.ctx.user, key)
        if d is None:
            return
        self.current = key
        self._set_content(self._build(d))

    def _build(self, d: explore.WarehouseDetail) -> QWidget:
        m, cur = self.money, d.currency
        full = lambda v: f"{v:,.0f} {cur}"   # noqa: E731
        import datetime as dt
        t = dt.date.today()
        soon = t + dt.timedelta(days=d.warning_days)
        w = QWidget()
        body = QVBoxLayout(w)
        body.setContentsMargins(4, 0, 4, 8)
        body.setSpacing(12)
        body.addWidget(_title_block(d.name, d.info, f"Stock on hand now ({fmt_date(t)})"))
        units = sum(p.units for p in d.products)
        expiring = [b for b in d.batches if t <= b[2] <= soon]
        expired = [b for b in d.batches if b[2] < t]
        tiles = [("Units on hand", f"{units:,}", f"{len(d.batches)} batch(es)", False),
                 ("Products", f"{len(d.products):,}",
                  f"{sum(1 for p in d.products if p.units <= p.reorder_level)} at/below reorder level", False)]
        if d.show_costs:
            tiles.append((f"Value at cost ({cur})", m(sum(p.value for p in d.products)), "", False))
        tiles += [("Expiring soon", f"{len(expiring)}", f"batches within {d.warning_days} days"
                   + (f" · {m(sum(b[4] for b in expiring))} {cur}" if d.show_costs and expiring else ""),
                   bool(expiring)),
                  ("Expired", f"{len(expired)}", "batches still in stock", bool(expired))]
        body.addLayout(_tiles(tiles))

        top = d.products[:10]
        if top:
            shown = list(reversed(top))
            val = (lambda p: p.value) if d.show_costs else (lambda p: p.units)
            card = ChartCard("Top products in this warehouse"
                             + (f" (top 10 of {len(d.products)})" if len(d.products) > 10 else ""),
                             min_height=max(120, 30 * len(shown) + 40))
            card.setFixedHeight(max(120, 30 * len(shown) + 40) + 70)

            def click(index, _s, _ids=[p.product_id for p in shown]):
                if 0 <= index < len(_ids):
                    self.drill("product", _ids[index])
            chart, unit = bar_chart([p.name for p in shown], [("Stock", [val(p) for p in shown], SINGLE)],
                                    money=d.show_costs, currency=cur, horizontal=True,
                                    fmt_full=full if d.show_costs else (lambda v: f"{v:,.0f} units"),
                                    on_click=click)
            card.set_chart(chart, unit, ["Product", f"Value ({cur})" if d.show_costs else "Units"],
                           [[p.name, f"{val(p):,.0f}"] for p in d.products],
                           subtitle=("Value at cost" if d.show_costs else "Units") + f" · {unit} · "
                           "click a bar to open the product", clickable=True)
            body.addWidget(card)

        prods = TableCard("Products", [Column("Product", stretch=True), Column("Units", True),
                                       Column("Batches", True), Column("Nearest expiry"),
                                       Column("Reorder level", True)]
                          + ([Column(f"Value ({cur})", True)] if d.show_costs else []),
                          "Double-click a product to see its sales and stock everywhere.", rows=12)
        prods.table.set_rows([(p.product_id, [p.name, (f"{p.units:,}", p.units), (f"{p.batches}", p.batches),
                                              p.nearest_expiry, (f"{p.reorder_level:,}", p.reorder_level)]
                               + ([(m(p.value), p.value)] if d.show_costs else [])) for p in d.products])
        prods.table.activated_id.connect(lambda pid: pid and self.drill("product", pid))
        prods.fit()
        body.addWidget(prods)

        batches = TableCard("Batches by expiry date", [Column("Product", stretch=True), Column("Batch"),
                                                       Column("Expiry"), Column("Units", True)]
                            + ([Column(f"Value ({cur})", True)] if d.show_costs else []),
                            "Earliest expiry first. Amber: expiring soon; red: expired.", rows=14)
        batches.table.set_rows([(i, [b[0], b[1], b[2], (f"{b[3]:,}", b[3])]
                                 + ([(m(b[4]), b[4])] if d.show_costs else []))
                                for i, b in enumerate(d.batches)],
                               row_colour=lambda i: expiry_colour(d.batches[i][2], d.warning_days))
        batches.fit()
        body.addWidget(batches)
        body.addStretch(1)
        return w

    def pdf_header(self) -> str:
        return f"{self.ctx.company_name} – Warehouse – {self.names.get(self.current, '')}"


class InvoiceDialog(QDialog):
    """Read-only view of one invoice's lines."""

    def __init__(self, parent: QWidget, invoice_id: int):
        super().__init__(parent)
        ctx = parent.ctx
        res = run_service(parent, explore.invoice_lines, ctx.user, invoice_id)
        self.setWindowTitle("Invoice")
        self.resize(980, 520)
        lay = QVBoxLayout(self)
        if res is None:
            return
        inv, lines, sp = res
        m = ctx.money
        import datetime as dt
        head = QLabel(
            f"<span style='font-size:15pt; font-weight:600; color:#0B3D24'>{inv.number}</span>"
            f" &nbsp; <b>{inv.status_on(dt.date.today())}</b><br>"
            f"{inv.bill_to_name} · issued {fmt_date(inv.issue_date)} · due {fmt_date(inv.due_date)}"
            f"<br><span style='color:#5F6B66'>Salesperson: {sp}</span>")
        head.setWordWrap(True)
        lay.addWidget(head)
        t = DataTable([Column("Product", stretch=True), Column("Batch"), Column("Expiry"),
                       Column("Qty", True), Column("Unit price", True), Column("Disc.", True),
                       Column("Net", True), Column("Tax", True), Column("Total", True)])
        t.set_rows([(ln.id, [ln.description, ln.batch_no, ln.expiry_date, (f"{ln.quantity:,}", ln.quantity),
                             (m(ln.unit_price), ln.unit_price),
                             (f"{ln.discount_pct:g}%" if ln.discount_pct else "", ln.discount_pct),
                             (m(ln.net_amount), ln.net_amount), (m(ln.tax_amount), ln.tax_amount),
                             (m(ln.line_total), ln.line_total)]) for ln in lines])
        lay.addWidget(t, 1)
        cur = ctx.currency
        tot = QLabel(f"Subtotal {m(inv.subtotal)} · Discount {m(inv.discount_total)} · Tax {m(inv.tax_total)}"
                     f" · <b>Total {m(inv.total)} {cur}</b> · Paid {m(inv.amount_paid)} · "
                     f"<b>Balance {m(inv.balance)} {cur}</b>")
        tot.setAlignment(Qt.AlignRight)
        lay.addWidget(tot)
        bar = QHBoxLayout()
        bar.addStretch(1)
        close = primary_button("Close")
        close.clicked.connect(self.accept)
        bar.addWidget(close)
        lay.addLayout(bar)
