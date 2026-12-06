"""Meeting dashboard: headline figures and charts, filterable by period, department
and salesperson, with a full-screen presentation mode and PDF export."""
from __future__ import annotations

import datetime as dt
from typing import Callable

from PySide6.QtCore import QMarginsF, QRect, Qt
from PySide6.QtGui import QFont, QKeySequence, QPageLayout, QPageSize, QPainter, QPdfWriter, QShortcut
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ...security import Perm
from ...services import analytics, reports
from ...services.sales import list_departments, list_salespeople
from ..charts import ORDINAL, SERIES, SINGLE, ChartCard, bar_chart, money_rows, scale_for
from ..widgets import Page, fmt_date, run_service


class Tile(QFrame):
    """Hero-number tile: big value, label, and an optional secondary line."""

    def __init__(self, label: str, on_click: Callable[[], None] | None = None):
        super().__init__()
        self.setObjectName("Card")
        self.setMinimumHeight(104)
        self.on_click = on_click
        if on_click:
            self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setSpacing(2)
        self.label = QLabel(label)
        self.label.setObjectName("CardLabel")
        self.value = QLabel("-")
        self.value.setObjectName("CardValue")
        self.note = QLabel("")
        self.note.setObjectName("Hint")
        self.note.setWordWrap(True)
        lay.addWidget(self.label)
        lay.addWidget(self.value)
        lay.addWidget(self.note)
        lay.addStretch(1)

    def set(self, value: str, note: str = "", alert: bool = False) -> None:
        self.value.setText(value)
        self.note.setText(note)
        self.value.setStyleSheet("color:#B91C1C;" if alert else "")

    def mousePressEvent(self, e):  # noqa: N802
        if self.on_click:
            self.on_click()
        super().mousePressEvent(e)


class DashboardPage(Page):
    title = "Dashboard"

    def __init__(self, ctx, navigate: Callable[[str], None] | None,
                 present: Callable[[bool], None] | None = None, parent=None):
        super().__init__(ctx, parent)
        self.navigate = navigate
        self.present = present
        self.presenting = False
        c = ctx.can
        self.show_sales = c(Perm.VIEW_SALES_PERFORMANCE)
        self.show_all = c(Perm.VIEW_ALL_SALES)

        # Filters: one row above everything -------------------------------------------
        self.period = QComboBox()
        for key, label in analytics.PERIODS:
            self.period.addItem(label, key)
        self.dept = QComboBox()
        self.salesperson = QComboBox()
        self.present_btn = QPushButton("Presentation mode")
        self.present_btn.setToolTip("Full screen for meetings (Esc to exit)")
        self.pdf_btn = QPushButton("Export PDF")
        self.present_btn.clicked.connect(lambda: self.toggle_presentation())
        self.pdf_btn.clicked.connect(self.export_pdf)
        bar = QHBoxLayout()
        self.period_label = QLabel("Period")
        bar.addWidget(self.period_label)
        bar.addWidget(self.period)
        if self.show_sales:
            bar.addWidget(QLabel("Department"))
            bar.addWidget(self.dept)
        if self.show_all:
            bar.addWidget(QLabel("Salesperson"))
            bar.addWidget(self.salesperson)
        bar.addStretch(1)
        bar.addWidget(self.present_btn)
        bar.addWidget(self.pdf_btn)
        self.layout_.addLayout(bar)
        if not self.show_sales:
            self.period.setVisible(False)
            self.period_label.setVisible(False)

        # Scrollable content -------------------------------------------------------------
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("DashContent")
        scroll.setWidget(self.content)
        self.layout_.addWidget(scroll, 1)
        body = QVBoxLayout(self.content)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(12)
        self.headline = QLabel()
        self.headline.setStyleSheet("font-size: 13pt; color: #0B3D24;")
        self.headline.setWordWrap(True)
        body.addWidget(self.headline)

        # KPI tiles
        tiles = QGridLayout()
        tiles.setSpacing(12)
        self.tiles: dict[str, Tile] = {}
        cur = ctx.currency
        specs = []
        if self.show_sales:
            specs += [("net", f"Net sales excl. tax ({cur})", "Invoices"),
                      ("invoices", "Invoices issued", "Invoices")]
            if c(Perm.VIEW_COSTS):
                specs.append(("margin", f"Gross margin ({cur})", None))
            specs.append(("outstanding", f"Outstanding ({cur})", "Invoices"))
        if c(Perm.VIEW_STOCK):
            specs += [("stock", f"Stock value at cost ({cur})" if c(Perm.VIEW_COSTS) else "Units in stock",
                       "Stock"),
                      ("expiring", "Expiring soon", "Reports")]
        for i, (key, label, target) in enumerate(specs):
            t = Tile(label, (lambda tg=target: navigate(tg)) if target and navigate else None)
            self.tiles[key] = t
            tiles.addWidget(t, 0, i)
        body.addLayout(tiles)

        # Charts
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards: dict[str, ChartCard] = {}
        chart_specs = []
        if self.show_sales:
            chart_specs.append(("trend", "Net sales by month, by department"))
            chart_specs.append(("people", "Sales by salesperson") if self.show_all
                               else ("customers", "My top customers"))
            chart_specs.append(("products", "Top 10 products"))
            if self.show_all:
                chart_specs.append(("customers", "Top 10 customers"))
            chart_specs.append(("ageing", "Money owed, by days overdue"))
        if c(Perm.VIEW_STOCK):
            chart_specs.append(("warehouses", "Stock by warehouse"))
        for i, (key, title) in enumerate(chart_specs):
            card = ChartCard(title)
            self.cards[key] = card
            if key == "trend":
                grid.addWidget(card, 0, 0, 1, 2)       # full width: the main story
            else:
                j = i - (1 if "trend" in self.cards else 0)
                grid.addWidget(card, 1 + j // 2, j % 2)
        body.addLayout(grid)

        # Action items (to-do counts)
        self.todo_title = QLabel("Action items")
        self.todo_title.setStyleSheet("font-weight: 600; font-size: 11pt; color: #0B3D24;")
        body.addWidget(self.todo_title)
        todo = QGridLayout()
        todo.setSpacing(12)
        self.todo: dict[str, Tile] = {}
        todo_specs = []
        if c(Perm.VIEW_SALES_ORDERS):
            todo_specs += [("orders_awaiting_approval", "Orders awaiting approval", "Customer Orders"),
                           ("orders_to_pick", "Orders to pick", "Customer Orders"),
                           ("orders_to_dispatch", "Orders to dispatch", "Customer Orders")]
            if c(Perm.CREATE_INVOICES):
                todo_specs.append(("orders_to_invoice", "Dispatched, not invoiced", "Customer Orders"))
        if c(Perm.VIEW_PURCHASE_ORDERS):
            todo_specs += [("pos_awaiting_approval", "POs awaiting approval", "Purchase Orders"),
                           ("pos_to_receive", "POs to receive", "Purchase Orders")]
        if c(Perm.VIEW_STOCK):
            todo_specs += [("low_stock", "Products at/below reorder level", "Reports"),
                           ("expired_on_hand", "Expired batches in stock", "Stock")]
        for i, (key, label, target) in enumerate(todo_specs):
            t = Tile(label, (lambda tg=target: navigate(tg)) if navigate else None)
            t.setMinimumHeight(84)
            self.todo[key] = t
            todo.addWidget(t, i // 4, i % 4)
        body.addLayout(todo)
        body.addStretch(1)

        esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        esc.setContext(Qt.WidgetWithChildrenShortcut)
        esc.activated.connect(lambda: self.presenting and self.toggle_presentation(False))
        self._loaded_filters = False
        self._print_scope = ""
        self.period.currentIndexChanged.connect(lambda _i: self.refresh())
        self.dept.currentIndexChanged.connect(lambda _i: self.refresh())
        self.salesperson.currentIndexChanged.connect(lambda _i: self.refresh())

    # ------------------------------------------------------------------------------
    def _load_filters(self):
        data = run_service(self, lambda s: (
            [(d.name, d.id) for d in list_departments(s)],
            [(u.full_name, u.id) for u in list_salespeople(s, include_inactive=True)]))
        if data is None:
            return
        for combo, items, all_label in [(self.dept, data[0], "All departments"),
                                        (self.salesperson, data[1], "All salespeople")]:
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(all_label, None)
            for text, val in items:
                combo.addItem(text, val)
            combo.blockSignals(False)
        self._loaded_filters = True

    def money(self, v) -> str:
        return self.ctx.money(v)

    def refresh(self):
        if not self._loaded_filters:
            self._load_filters()
        scale = 1.25 if self.presenting else 1.0
        d = run_service(self, analytics.meeting_data, self.ctx.user, self.period.currentData(),
                        self.dept.currentData() if self.show_sales else None,
                        self.salesperson.currentData() if self.show_all else None)
        todo = run_service(self, reports.dashboard, self.ctx.user)
        if d is None:
            return
        p = d.period
        who = self.ctx.user.full_name
        self._print_scope = (f"{p.label} ({fmt_date(p.start)} – {fmt_date(p.end)}), {d.scope_label}"
                             if self.show_sales else who)
        if self.show_sales:
            self.headline.setText(
                f"<b>{p.label}</b> &nbsp;<span style='color:#5F6B66'>{fmt_date(p.start)} – {fmt_date(p.end)}"
                f" &nbsp;·&nbsp; {d.scope_label}</span>")
        else:
            self.headline.setText(f"Welcome, <b>{who}</b> <span style='color:#5F6B66'>"
                                  f"({self.ctx.user.role.label})</span>")
        cur = d.currency
        full = lambda v: f"{v:,.0f} {cur}"   # noqa: E731

        # tiles
        if "net" in self.tiles:
            ch = d.change_pct
            if ch is None:
                note = "No sales in the previous period"
            elif ch > 500:
                note = f"▲ {d.net_sales / d.prev_net_sales:,.0f}× previous period ({self.money(d.prev_net_sales)})"
            else:
                note = (f"{'▲' if ch >= 0 else '▼'} {abs(ch):.0f}% vs previous period "
                        f"({self.money(d.prev_net_sales)})")
            self.tiles["net"].set(self.money(d.net_sales), note)
            self.tiles["invoices"].set(f"{d.invoice_count:,}", f"{d.period.label.lower()}")
        if "margin" in self.tiles:
            mp = d.margin_pct
            self.tiles["margin"].set(self.money(d.gross_margin or 0),
                                     f"{mp:.1f}% of net sales" if mp is not None else "")
        if "outstanding" in self.tiles:
            self.tiles["outstanding"].set(
                self.money(d.outstanding),
                f"{self.money(d.overdue)} overdue on {d.overdue_count} invoice(s)" if d.overdue_count
                else "Nothing overdue", alert=bool(d.overdue_count))
        if "stock" in self.tiles:
            self.tiles["stock"].set(self.money(d.stock_total) if d.show_costs else f"{d.stock_total:,.0f}",
                                    f"across {len(d.stock_by_warehouse)} warehouses")
            self.tiles["expiring"].set(
                f"{d.expiring_batches}",
                f"batches within {self.ctx.expiry_warning_days} days"
                + (f" ({self.money(d.expiring_value)} at cost)" if d.show_costs else ""),
                alert=bool(d.expiring_batches))

        # charts
        if "trend" in self.cards:
            # colour follows the department, not its position, so filters never repaint it
            series = [(name, d.monthly[name], SERIES[d.colour_order.index(name) % len(SERIES)])
                      for name in d.departments]
            has = any(any(v) for _n, v, _c in series)
            chart, unit = bar_chart(d.months, series, money=True, currency=cur, stacked=True,
                                    font_scale=scale, fmt_full=full) if has else (None, "")
            rows = [[m] + [self.money(d.monthly[n][i]) for n in d.departments]
                    + [self.money(sum(d.monthly[n][i] for n in d.departments))]
                    for i, m in enumerate(d.months)]
            self.cards["trend"].set_chart(chart, unit, ["Month"] + d.departments + ["Total"],
                                          rows if has else [],
                                          subtitle=f"Last 12 months to {fmt_date(p.end)}, net of tax · {unit}")
        for key, items in [("people", d.by_salesperson), ("products", d.top_products),
                           ("customers", d.top_customers)]:
            if key in self.cards:
                items = list(reversed(items))           # largest at the top
                chart, unit = bar_chart([n for n, _ in items], [("Net sales", [v for _, v in items], SINGLE)],
                                        money=True, currency=cur, horizontal=True, font_scale=scale,
                                        fmt_full=full) if items else (None, "")
                self.cards[key].set_chart(chart, unit, ["Name", f"Net sales ({cur})"],
                                          money_rows(list(reversed(items)), lambda v: f"{v:,.0f}"),
                                          subtitle=f"{p.label} · {unit}" if items else p.label)
        if "ageing" in self.cards:
            cats = [n for n, _ in d.ageing]
            vals = [v for _, v in d.ageing]
            has = any(vals)
            chart, unit = _ageing_chart(cats, vals, cur, scale, full) if has else (None, "")
            self.cards["ageing"].set_chart(chart, unit, ["Age", f"Amount ({cur})"],
                                           money_rows(d.ageing, lambda v: f"{v:,.0f}") if has else [],
                                           subtitle=f"Unpaid balances today · {unit}" if has else "Nothing owed")
        if "warehouses" in self.cards:
            items = list(reversed(d.stock_by_warehouse))
            money = d.show_costs
            chart, unit = bar_chart([n.split(" (")[0] for n, _ in items],
                                    [("Stock", [v for _, v in items], SINGLE)], money=money,
                                    currency=cur, horizontal=True, font_scale=scale,
                                    fmt_full=full if money else (lambda v: f"{v:,.0f} units"))
            self.cards["warehouses"].set_chart(
                chart, unit, ["Warehouse", f"Value at cost ({cur})" if money else "Units"],
                [[n, f"{v:,.0f}"] for n, v in d.stock_by_warehouse],
                subtitle=("Value at cost · " if money else "Units on hand · ") + unit + " · now")

        if todo is not None:
            alerts = {"expired_on_hand", "low_stock"}
            for key, tile in self.todo.items():
                v = getattr(todo, key)
                tile.set(f"{v:,}", alert=key in alerts and bool(v))

    # -- meeting tools ------------------------------------------------------------------
    def toggle_presentation(self, on: bool | None = None):
        self.presenting = (not self.presenting) if on is None else on
        self.present_btn.setText("Exit presentation" if self.presenting else "Presentation mode")
        if self.present:
            self.present(self.presenting)
        size = "26pt" if self.presenting else ""
        self.content.setStyleSheet(f"#CardValue {{ font-size: {size}; }}" if size else "")
        self.refresh()

    def export_pdf(self):
        default = f"Dashboard_{dt.date.today():%Y-%m-%d}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Export dashboard", default, "PDF files (*.pdf)")
        if path:
            self.render_pdf(path)

    def render_pdf(self, path: str) -> None:
        """Landscape A4 PDF of the dashboard, split across pages if needed."""
        writer = QPdfWriter(path)
        writer.setPageSize(QPageSize(QPageSize.A4))
        writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape,
                                         QMarginsF(10, 10, 10, 10), QPageLayout.Millimeter))
        writer.setResolution(150)
        writer.setTitle("Dashboard")
        cards = list(self.cards.values())
        for c in cards:
            c.table_btn.setVisible(False)
        pix = self.content.grab()
        for c in cards:
            c.table_btn.setVisible(True)
        # Page breaks may only fall where a row of tiles/charts starts, never through one.
        boxes = [w for w in self.content.findChildren(QFrame) if w.objectName() == "Card" and w.isVisible()]
        tops = sorted({w.mapTo(self.content, w.rect().topLeft()).y() - 6 for w in boxes})
        painter = QPainter(writer)
        page = writer.pageLayout().paintRectPixels(writer.resolution())
        page = QRect(0, 0, page.width(), page.height())
        header_h = 60
        f = QFont()
        f.setPointSize(12)
        f.setBold(True)
        scale = page.width() / max(pix.width(), 1)
        slice_h = int((page.height() - header_h) / scale)
        y = 0
        first = True
        while y < pix.height():
            if not first:
                writer.newPage()
            painter.setFont(f)
            painter.drawText(QRect(0, 0, page.width(), header_h), Qt.AlignLeft | Qt.AlignVCenter,
                             f"{self.ctx.company_name} – Dashboard – {self._print_scope} – "
                             f"printed {dt.date.today():%d %b %Y}")
            end = y + slice_h
            if end < pix.height():
                fits = [t for t in tops if y < t <= end]
                end = max(fits) if fits else end
            end = min(end, pix.height())
            part = pix.copy(0, y, pix.width(), end - y)
            painter.drawPixmap(QRect(0, header_h, page.width(), int(part.height() * scale)), part)
            y = end
            first = False
        painter.end()


def _ageing_chart(cats, vals, cur, scale, full):
    """Receivables age buckets: one hue ramp, light (not yet due) -> dark (oldest).

    QBarSet colours a whole set, so each bucket gets its own set holding a single
    non-zero value in a stacked series; the bars still line up with their categories.
    """
    from PySide6.QtCharts import QStackedBarSeries
    from PySide6.QtGui import QColor, QCursor, QPen
    from PySide6.QtWidgets import QToolTip
    from PySide6.QtCharts import QBarSet
    chart, unit = bar_chart(cats, [("Amount owed", vals, ORDINAL[2])], money=True, currency=cur,
                            font_scale=scale, fmt_full=full)
    old = chart.series()[0]
    axes = chart.axes()
    div = scale_for([float(v) for v in vals], True, cur)[0]
    chart.removeSeries(old)
    stacked = QStackedBarSeries()
    for i, (c, v) in enumerate(zip(cats, vals)):
        bs = QBarSet(c)
        for j in range(len(cats)):
            bs.append(float(v) / div if j == i else 0.0)   # noqa: E501
        bs.setColor(QColor(ORDINAL[i % len(ORDINAL)]))
        bs.setPen(QPen(Qt.NoPen))

        def on_hover(state, _index, _c=c, _v=v):
            if state:
                QToolTip.showText(QCursor.pos(), f"{_c}\n{full(float(_v))}")
            else:
                QToolTip.hideText()
        bs.hovered.connect(on_hover)
        stacked.append(bs)
    stacked.setBarWidth(0.62)
    chart.addSeries(stacked)
    for ax in axes:
        stacked.attachAxis(ax)
    chart.legend().setVisible(False)
    return chart, unit
