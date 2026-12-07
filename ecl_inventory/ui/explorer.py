"""Drill-down tabs of the EOS Dashboard app.

Each tab lists every salesperson / product / customer / department (or warehouse) on the
left; picking one shows everything about it on the right. Bars in the detail charts open
the entity behind them, so a manager can follow a thread: department -> salesperson ->
customer -> invoice.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from ..clock import today as _today
from ..security import Perm
from ..services import explore
from ..services.explore import DIM_LABEL, from_row_key, row_key
from . import overview as ov
from .pages.dashboard import span
from .widgets import Column, DataTable, Page, expiry_colour, fmt_date, primary_button, run_service

RANK_ROWS = 8                       # rows in a ranked panel, as on the Overview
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


class TableCard(ov.Panel):
    """A panel holding a table (same look as the Overview panels), with CSV export."""

    def __init__(self, title: str, columns: list[Column], hint: str = "", rows: int = 12):
        super().__init__(title)
        self.title_text = title
        export = QPushButton("Export CSV")
        export.setProperty("screen_only", True)
        export.setStyleSheet("QPushButton { padding: 3px 10px; }")
        export.clicked.connect(lambda: self.table.export_csv(self, f"{title.lower().replace(' ', '_')}.csv"))
        self.right.addWidget(export, alignment=Qt.AlignTop)
        if hint:
            self.setToolTip(hint)
        self.table = DataTable(columns)
        self.max_rows = rows
        self.lay.addWidget(self.table)

    def fit(self) -> None:
        n = min(max(self.table.rowCount(), 1), self.max_rows)
        self.set_big(f"{self.table.rowCount():,}",
                     f"{self.max_rows} visible, scroll for more" if self.table.rowCount() > self.max_rows else "")
        self.table.setFixedHeight(self.table.horizontalHeader().height() + 28 * n + 6)


def _title_block(name: str, info: str, period_line: str) -> QWidget:
    """Entity name with a quiet line under it, in the Overview's headline style."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(2, 0, 0, 0)
    lay.setSpacing(2)
    n = QLabel(name)
    n.setStyleSheet("font-size: 15pt; font-weight: 600; color: #0B3D24;")
    n.setWordWrap(True)
    lay.addWidget(n)
    sub = " &nbsp;·&nbsp; ".join(t for t in (info, period_line) if t)
    if sub:
        lab = QLabel(f"<span style='color:#5F6B66; font-size:10.5pt'>{sub}</span>")
        lab.setWordWrap(True)
        lay.addWidget(lab)
    return w


def _kpi_strip(specs: list[dict]) -> QFrame:
    """One white card of KPI tiles, as on the Overview. Each spec: label, value, unit, note
    (HTML), tip (exact figures), bars (optional mini trend) and open_last."""
    strip = QFrame()
    strip.setObjectName("Card")
    sl = QHBoxLayout(strip)
    sl.setContentsMargins(6, 6, 6, 6)
    sl.setSpacing(6)
    for spec in specs:
        t = ov.KpiTile(spec["label"])
        t.setCursor(Qt.ArrowCursor)
        t.set(spec["value"], spec.get("unit", ""), spec.get("note", ""))
        t.setToolTip(spec.get("tip", ""))
        if spec.get("bars"):
            t.bars.set(spec["bars"], ov.MONEY, spec.get("open_last", False))
        else:
            t.bars.setFixedHeight(0)
        sl.addWidget(t, 1)
    return strip


def _quiet(text: str) -> str:
    return f"<span style='color:#66706a'>{text}</span>"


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
        self.summary.setTextFormat(Qt.RichText)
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
        self.sort = self.sort_box(self.table, self.sort_options(), key=f"dash_{self.kind}")
        sort_bar = QHBoxLayout()
        sort_bar.addWidget(self.sort)
        sort_bar.addStretch(1)
        ll.addLayout(sort_bar)
        ll.addWidget(self.table, 1)
        tip = QLabel("Click a row to see its details.")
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

    def sort_options(self) -> list[tuple[str, int, bool]]:
        return [("Name A-Z", 0, False)]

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

    def sort_options(self) -> list[tuple[str, int, bool]]:
        opts = [("Highest sales", 1, True), ("Biggest growth", 2, True), ("Name A-Z", 0, False)]
        if self.owed_col is not None:
            opts.append(("Most owed", self.owed_col, True))
            opts.append(("Most overdue", self.owed_col + 1, True))
        return opts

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
        base = f"vs {span(p.prev_start, p.prev_end, p.prev_end.year != p.end.year)}"
        self.summary.setText(
            f"<span style='font-size:13pt; color:#0B3D24; font-weight:600'>{p.label}</span>"
            f"<span style='color:#5F6B66'>&nbsp; {span(p.start, p.end)} {p.end.year}</span><br>"
            f"<span style='color:#46514b'>{len([r for r in b.rows if r.net])} {PLURAL[self.kind]} · "
            f"<b>{ov.compact(t.net)}</b> {b.currency}</span> &nbsp; {ov.delta_html(t.net, t.prev, base)}")
        self.summary.setToolTip(f"Total net sales {m(t.net)} {b.currency}\n{_change_note(t, m)}")

    def show_detail(self, key) -> None:
        d = run_service(self, explore.detail, self.ctx.user, self.kind, from_row_key(key), *self._args())
        if d is None:
            return
        self.current = key
        self._set_content(self._build(d))

    def _build(self, d: explore.Detail) -> QWidget:
        m, cur, r, p = self.money, d.currency, d.row, d.period
        full = lambda v: f"{float(v):,.0f} {cur}"   # noqa: E731
        base = f"vs {span(p.prev_start, p.prev_end, p.prev_end.year != p.end.year)}"
        w = QWidget()
        body = QVBoxLayout(w)
        body.setContentsMargins(4, 0, 8, 8)
        body.setSpacing(16)
        body.addWidget(_title_block(d.name, d.info, f"{p.label}, {span(p.start, p.end)} {p.end.year}"))

        # KPI strip ---------------------------------------------------------------------------
        t = _today()
        open_month = p.end.year == t.year and p.end.month == t.month
        tiles = [dict(label="Net sales", value=ov.compact(r.net), unit=cur,
                      note=ov.delta_html(r.net, r.prev, base), bars=[float(v) for v in d.trend],
                      open_last=open_month,
                      tip=f"Net sales excluding tax: {full(r.net)}\nPrevious period: {full(r.prev)}\n"
                          "Bars: the last 12 months"),
                 dict(label="Invoices", value=f"{r.invoice_count:,}",
                      note=_quiet(f"avg {ov.compact(r.avg_invoice)} {cur}") if r.invoice_count else "")]
        if self.kind == "product":
            tiles.append(dict(label="Units sold", value=f"{r.qty:,}",
                              note=_quiet(f"to {len(r.customers)} customer(s)")))
        elif self.kind == "customer":
            tiles.append(dict(label="Products bought", value=f"{len(r.products):,}",
                              note=_quiet(f"{r.qty:,} units")))
        else:
            tiles.append(dict(label="Customers", value=f"{len(r.customers):,}",
                              note=_quiet(f"{len(r.products)} product(s)")))
        if d.show_costs and r.margin is not None:
            mp = r.margin_pct
            tiles.append(dict(label="Gross margin", value=ov.compact(r.margin), unit=cur,
                              note=ov.chip_html("below cost") if r.margin < 0 else
                              _quiet(f"{mp:.1f}% of sales" if mp is not None else ""),
                              tip=f"Gross margin: {full(r.margin)}"))
        if self.kind == "product":
            units = sum(s.qty for s in d.stock)
            val = sum((s.value or 0) for s in d.stock)
            whs = len({s.warehouse for s in d.stock})
            tiles.append(dict(label="In stock now", value=f"{units:,}", unit="units",
                              note=ov.chip_html("out of stock") if units == 0 else
                              _quiet(f"{whs} warehouse(s)" + (f" · {ov.compact(val)} {cur}" if d.show_costs else "")),
                              tip=f"{units:,} units" + (f", {full(val)} at cost" if d.show_costs else "")))
        else:
            tiles.append(dict(label="Owed now", value=ov.compact(r.outstanding or 0), unit=cur,
                              note=ov.chip_html(f"{ov.compact(r.overdue)} overdue") if r.overdue
                              else _quiet("nothing overdue"),
                              tip=f"Unpaid balances today: {full(r.outstanding or 0)}"
                                  + (f"\nOverdue: {full(r.overdue)}" if r.overdue else "")))
        body.addWidget(_kpi_strip(tiles))

        # Net sales by month ------------------------------------------------------------------
        trend = ov.Panel(f"Net sales by month · {cur}")
        total = sum(float(v) for v in d.trend)
        trend.set_big(ov.compact(total), "last 12 months" if total else "no sales in the last 12 months")
        headers = ["Month", f"Net sales ({cur})"] + (["Units"] if self.kind == "product" else [])
        rows = [[mo, f"{float(v):,.0f}"] + ([f"{q:,}"] if self.kind == "product" else [])
                for mo, v, q in zip(d.months, d.trend, d.trend_qty)]
        trend.table_button(lambda: ov.show_table(self, f"{d.name} – net sales by month", headers, rows))
        bars = ov.MonthBars()
        bars.setMinimumHeight(230)
        bars.set([mo.split()[0] for mo in d.months], d.months, [("Net sales", d.trend, ov.MONEY)],
                 open_last=open_month, money=True, fmt=full)
        trend.lay.addWidget(bars, 1)
        body.addWidget(trend)

        # Ranked splits ----------------------------------------------------------------------------
        panels = []
        for dim in SPLIT_ORDER[self.kind]:
            items = d.splits.get(dim, [])
            if dim == "department" and len(items) < 2:
                continue                                   # one department: nothing to compare
            if dim == "salesperson" and not self.ctx.can(Perm.VIEW_ALL_SALES):
                continue
            panels.append(self._split_panel(dim, items, d, full, base))
        if d.ageing and any(v for _n, v in d.ageing):
            panels.append(self._ageing_panel(d, full))
        per_row = 2                       # the detail sits beside the list: two panels fit
        for k in range(0, len(panels), per_row):
            row = QHBoxLayout()
            row.setSpacing(16)
            chunk = panels[k:k + per_row]
            n = max((getattr(pn, "rank_rows", 0) for pn in chunk), default=0)
            for pnl in chunk:
                lst = getattr(pnl, "rank_list", None)
                if lst is not None:        # same height side by side
                    lst.setMinimumHeight(int(lst.row_h() * n + lst.header_h() + 4))
                row.addWidget(pnl, 1)
            if len(chunk) < per_row:
                row.addStretch(1)
            body.addLayout(row)

        if self.kind == "product" and d.stock:
            stock = TableCard(f"Stock on hand · {cur}" if d.show_costs else "Stock on hand",
                              [Column("Warehouse", stretch=True), Column("Batch"),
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
        inv = TableCard(f"Invoices · {p.label.lower()}", [c for _k, c, _f in cols],
                        "Newest first. Double-click an invoice to see its lines.", rows=14)
        inv.table.set_rows([(i.id, [f(i) for _k, _c, f in cols]) for i in d.invoices], status_col=len(cols) - 1)
        inv.table.activated_id.connect(lambda inv_id: inv_id and InvoiceDialog(self, inv_id).exec())
        inv.fit()
        body.addWidget(inv)
        body.addStretch(1)
        return w

    def _split_panel(self, dim, items, d, full, base) -> ov.Panel:
        cur, p = d.currency, d.period
        prev = d.split_prev.get(dim, {})
        shown = items[:RANK_ROWS]
        panel = ov.Panel(f"{SPLIT_TITLE[dim]} · {cur}")
        panel.set_big(f"{len(items):,}", f"top {len(shown)} shown" if len(items) > len(shown) else "")
        keys = [row_key(k) for k, _n, _v in shown]
        lst = ov.RankList()
        lst.set([(n, v, prev.get(k, 0)) for k, n, v in shown],
                ("Name", base), full,
                on_click=lambda i, _dim=dim, _keys=keys: self.drill(_dim, _keys[i]))
        panel.table_button(lambda: ov.show_table(
            self, f"{d.name} – {SPLIT_TITLE[dim].lower()}",
            [DIM_LABEL[dim], f"Net sales ({cur})", "Previous period"],
            [[n, f"{float(v):,.0f}", f"{float(prev.get(k, 0)):,.0f}"] for k, n, v in items]))
        panel.lay.addWidget(lst)
        panel.lay.addStretch(1)
        panel.rank_list, panel.rank_rows = lst, len(shown)
        return panel

    def _ageing_panel(self, d, full) -> ov.Panel:
        cur = d.currency
        total = sum(float(v) for _n, v in d.ageing)
        overdue = total - float(dict(d.ageing).get("Not due", 0))
        panel = ov.Panel(f"Money owed · {cur}")
        panel.set_big(ov.compact(total))
        note = QLabel(ov.chip_html(f"{ov.compact(overdue)} overdue") if overdue else _quiet("nothing overdue"))
        note.setTextFormat(Qt.RichText)
        panel.right.addWidget(note, alignment=Qt.AlignTop)
        bar = ov.OwedBar()
        bar.set(d.ageing, full)
        panel.lay.addWidget(bar)
        panel.lay.addStretch(1)
        return panel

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

    def sort_options(self) -> list[tuple[str, int, bool]]:
        cols = [c.title for c in self.columns]
        opts = []
        if "Value at cost" in cols:
            opts.append(("Highest value", cols.index("Value at cost"), True))
        opts += [("Most units", cols.index("Units"), True),
                 ("Most expiring", cols.index("Expiring soon"), True), ("Name A-Z", 0, False)]
        return opts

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
        val = f" · <b>{ov.compact(sum(r.value for r in rows))}</b> {cur} at cost" if costs else ""
        self.summary.setText(
            f"<span style='font-size:13pt; color:#0B3D24; font-weight:600'>Stock on hand now</span>"
            f"<span style='color:#5F6B66'>&nbsp; {fmt_date(_today())}</span><br>"
            f"<span style='color:#46514b'>{len(rows)} warehouses · {total_units:,} units{val}</span>")
        self.summary.setToolTip(f"Expiring soon = within {days} days")

    def show_detail(self, key) -> None:
        d = run_service(self, explore.warehouse_detail, self.ctx.user, key)
        if d is None:
            return
        self.current = key
        self._set_content(self._build(d))

    def _build(self, d: explore.WarehouseDetail) -> QWidget:
        m, cur = self.money, d.currency
        full = lambda v: f"{float(v):,.0f} {cur}"   # noqa: E731
        import datetime as dt
        t = _today()
        soon = t + dt.timedelta(days=d.warning_days)
        w = QWidget()
        body = QVBoxLayout(w)
        body.setContentsMargins(4, 0, 8, 8)
        body.setSpacing(16)
        body.addWidget(_title_block(d.name, d.info, f"stock on hand now, {fmt_date(t)}"))
        units = sum(p.units for p in d.products)
        expiring = [b for b in d.batches if t <= b[2] <= soon]
        expired = [b for b in d.batches if b[2] < t]
        low = sum(1 for p in d.products if p.units <= p.reorder_level)
        value = sum(p.value for p in d.products) if d.show_costs else 0
        tiles = [dict(label="Units on hand", value=f"{units:,}", note=_quiet(f"{len(d.batches)} batch(es)")),
                 dict(label="Products", value=f"{len(d.products):,}",
                      note=ov.chip_html(f"{low} at reorder level") if low else _quiet("all above reorder level"))]
        if d.show_costs:
            tiles.append(dict(label="Value at cost", value=ov.compact(value), unit=cur, tip=full(value)))
        exp_val = sum(b[4] for b in expiring) if d.show_costs else 0
        tiles += [dict(label="Expiring soon", value=f"{len(expiring)}", unit="batches",
                       note=(ov.chip_html(f"within {d.warning_days} days"
                                          + (f" · {ov.compact(exp_val)} {cur}" if d.show_costs else ""))
                             if expiring else _quiet(f"none within {d.warning_days} days"))),
                  dict(label="Expired", value=f"{len(expired)}", unit="batches",
                       note=ov.chip_html("still in stock") if expired else _quiet("none in stock"))]
        body.addWidget(_kpi_strip(tiles))

        if d.products:
            val = (lambda p: p.value) if d.show_costs else (lambda p: p.units)
            shown = d.products[:10]
            panel = ov.Panel("Top products · " + (f"at cost, {cur}" if d.show_costs else "units"))
            panel.set_big(f"{len(d.products):,}", f"top {len(shown)} shown" if len(d.products) > 10 else "")
            ids = [p.product_id for p in shown]
            lst = ov.RankList()
            lst.set([(p.name, val(p), 0) for p in shown],
                    ("Product", "Value at cost" if d.show_costs else "Units"),
                    full if d.show_costs else (lambda v: f"{float(v):,.0f} units"),
                    on_click=lambda i: self.drill("product", ids[i]), show_delta=False,
                    short=None if d.show_costs else (lambda v: f"{float(v):,.0f}"))
            panel.table_button(lambda: ov.show_table(
                self, f"{d.name} – products", ["Product", f"Value ({cur})" if d.show_costs else "Units"],
                [[p.name, f"{float(val(p)):,.0f}"] for p in d.products]))
            panel.lay.addWidget(lst)
            body.addWidget(panel)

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
        head = QLabel(
            f"<span style='font-size:15pt; font-weight:600; color:#0B3D24'>{inv.number}</span>"
            f" &nbsp; <b>{inv.status_on(_today())}</b><br>"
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
