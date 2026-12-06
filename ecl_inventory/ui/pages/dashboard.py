"""Overview tab of the EOS Dashboard app: headline figures, charts and action items."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ...security import Perm
from ...services import analytics, explore, reports
from ..charts import ORDINAL, SERIES, SINGLE, ChartCard, bar_chart, money_rows, scale_for
from ..widgets import Page, fmt_date, run_service

PLURAL = {"salesperson": "salespeople", "product": "products", "customer": "customers"}
BARS = 12          # bars per ranked chart; the Table button lists everyone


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
    """Overview tab of the EOS Dashboard app. Filters come from the window; clicking a
    bar or tile opens the matching drill-down tab through ``drill(kind, id)``."""
    title = "Overview"

    def __init__(self, ctx, filters: Callable[[], dict], drill: Callable[[str, object], None] | None = None,
                 parent=None):
        super().__init__(ctx, parent)
        self.filters = filters
        self.drill = drill
        self.presenting = False
        c = ctx.can
        self.show_sales = c(Perm.VIEW_SALES_PERFORMANCE)
        self.show_all = c(Perm.VIEW_ALL_SALES)
        self._dept_ids: dict[str, int | None] = {}
        self._ids: dict[str, list] = {}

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
            specs += [("net", f"Net sales excl. tax ({cur})", "department"),
                      ("invoices", "Invoices issued", "customer")]
            if c(Perm.VIEW_COSTS):
                specs.append(("margin", f"Gross margin ({cur})", "product"))
            specs.append(("outstanding", f"Outstanding ({cur})", "customer"))
        if c(Perm.VIEW_STOCK):
            specs += [("stock", f"Stock value at cost ({cur})" if c(Perm.VIEW_COSTS) else "Units in stock",
                       "warehouse"),
                      ("expiring", "Expiring soon", "warehouse")]
        for i, (key, label, target) in enumerate(specs):
            arg = "owed" if key == "outstanding" else None
            t = Tile(label, (lambda tg=target, a=arg: drill(tg, a)) if drill else None)
            if drill:
                t.setToolTip("Click for the breakdown")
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
                               else ("customers", "My sales by customer"))
            chart_specs.append(("products", "Sales by product"))
            if self.show_all:
                chart_specs.append(("customers", "Sales by customer"))
            chart_specs.append(("ageing", "Money owed, by days overdue"))
        if c(Perm.VIEW_STOCK):
            chart_specs.append(("warehouses", "Stock by warehouse"))
        for i, (key, title) in enumerate(chart_specs):
            card = ChartCard(title, min_height=300 if key in ("people", "products", "customers") else 280)
            self.cards[key] = card
            if key == "trend":
                grid.addWidget(card, 0, 0, 1, 2)       # full width: the main story
            else:
                j = i - (1 if "trend" in self.cards else 0)
                grid.addWidget(card, 1 + j // 2, j % 2)
        body.addLayout(grid)

        # Action items (to-do counts)
        self.todo_title = QLabel("Action items")
        self.todo_title.setStyleSheet("font-weight: 600; font-size: 12pt; color: #0B3D24;")
        body.addWidget(self.todo_title)
        todo = QGridLayout()
        todo.setSpacing(12)
        self.todo: dict[str, Tile] = {}
        todo_specs = []
        if c(Perm.VIEW_SALES_ORDERS):
            todo_specs += [("orders_awaiting_approval", "Orders awaiting approval"),
                           ("orders_to_pick", "Orders to pick"),
                           ("orders_to_dispatch", "Orders to dispatch")]
            if c(Perm.CREATE_INVOICES):
                todo_specs.append(("orders_to_invoice", "Dispatched, not invoiced"))
        if c(Perm.VIEW_PURCHASE_ORDERS):
            todo_specs += [("pos_awaiting_approval", "POs awaiting approval"),
                           ("pos_to_receive", "POs to receive")]
        if c(Perm.VIEW_STOCK):
            todo_specs += [("low_stock", "Products at/below reorder level"),
                           ("expired_on_hand", "Expired batches in stock")]
        for i, (key, label) in enumerate(todo_specs):
            t = Tile(label)
            t.setMinimumHeight(84)
            self.todo[key] = t
            todo.addWidget(t, i // 4, i % 4)
        body.addLayout(todo)
        body.addStretch(1)
        self._print_scope = ""

    # ------------------------------------------------------------------------------
    def money(self, v) -> str:
        return self.ctx.money(v)

    def _click(self, kind: str, key: str):
        """Bar click -> drill-down for the entity behind that bar."""
        if not self.drill:
            return None

        def go(index: int, _series: int = 0) -> None:
            ids = self._ids.get(key, [])
            if 0 <= index < len(ids):
                self.drill(kind, ids[index])
        return go

    def refresh(self):
        f = self.filters()
        scale = 1.25 if self.presenting else 1.0
        d = run_service(self, analytics.meeting_data, self.ctx.user, f["period_key"],
                        f["department_id"] if self.show_sales else None,
                        f["salesperson_id"] if self.show_all else None, f["start"], f["end"])
        todo = run_service(self, reports.dashboard, self.ctx.user)
        if d is None:
            return
        tops = {}
        if self.show_sales:
            for dim in ("salesperson", "product", "customer", "department"):
                b = run_service(self, explore.breakdown, self.ctx.user, dim, f["period_key"], f["start"],
                                f["end"], f["department_id"], f["salesperson_id"] if self.show_all else None)
                tops[dim] = b.rows if b else []
            self._dept_ids = {r.name: explore.row_key(r.id) for r in tops["department"]}
        whs = run_service(self, explore.warehouses, self.ctx.user) if self.ctx.can(Perm.VIEW_STOCK) else None
        p = d.period
        who = self.ctx.user.full_name
        self._print_scope = (f"{p.label} ({fmt_date(p.start)} – {fmt_date(p.end)}), {d.scope_label}"
                             if self.show_sales else who)
        if self.show_sales:
            self.headline.setText(
                f"<b>{p.label}</b> &nbsp;<span style='color:#5F6B66'>{fmt_date(p.start)} – {fmt_date(p.end)}"
                f" &nbsp;·&nbsp; {d.scope_label}</span>"
                + ("<br><span style='color:#5F6B66; font-size:9.5pt'>Click any bar or figure to see "
                   "the details behind it.</span>" if self.drill and not self.presenting else ""))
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

            def trend_click(_month: int, si: int) -> None:
                if self.drill and 0 <= si < len(d.departments):
                    self.drill("department", self._dept_ids.get(d.departments[si]))
            chart, unit = bar_chart(d.months, series, money=True, currency=cur, stacked=True,
                                    font_scale=scale, fmt_full=full,
                                    on_click=trend_click if self.drill else None) if has else (None, "")
            rows = [[m] + [self.money(d.monthly[n][i]) for n in d.departments]
                    + [self.money(sum(d.monthly[n][i] for n in d.departments))]
                    for i, m in enumerate(d.months)]
            self.cards["trend"].set_chart(chart, unit, ["Month"] + d.departments + ["Total"],
                                          rows if has else [],
                                          subtitle=f"Calendar months (1st to month end), {d.months[0]} – "
                                                   f"{d.months[-1]}, net of tax · {unit}",
                                          clickable=bool(self.drill))
        for key, dim in [("people", "salesperson"), ("products", "product"), ("customers", "customer")]:
            if key not in self.cards:
                continue
            rows = [r for r in tops.get(dim, []) if r.net > 0]
            top = rows[:BARS]
            items = list(reversed(top))           # largest at the top
            self._ids[key] = [explore.row_key(r.id) for r in items]
            chart, unit = bar_chart([r.name for r in items], [("Net sales", [r.net for r in items], SINGLE)],
                                    money=True, currency=cur, horizontal=True, font_scale=scale,
                                    fmt_full=full, on_click=self._click(dim, key)) if items else (None, "")
            total = sum((r.net for r in rows), 0)
            shown = (f"top {BARS} of {len(rows)} {PLURAL[dim]}" if len(rows) > BARS
                     else f"{len(rows)} {PLURAL[dim] if len(rows) != 1 else dim}")
            self.cards[key].set_chart(
                chart, unit, ["Name", f"Net sales ({cur})", "Share"],
                [[r.name, f"{r.net:,.0f}", f"{r.net / total * 100:.1f}%"] for r in rows],
                subtitle=f"{p.label} · {shown} · {unit}" if items else p.label,
                clickable=bool(self.drill))
        if "ageing" in self.cards:
            cats = [n for n, _ in d.ageing]
            vals = [v for _, v in d.ageing]
            has = any(vals)
            chart, unit = _ageing_chart(cats, vals, cur, scale, full,
                                        (lambda: self.drill("customer", "owed")) if self.drill else None) \
                if has else (None, "")
            self.cards["ageing"].set_chart(chart, unit, ["Age", f"Amount ({cur})"],
                                           money_rows(d.ageing, lambda v: f"{v:,.0f}") if has else [],
                                           subtitle=f"Unpaid balances today · {unit}" if has else "Nothing owed",
                                           clickable=bool(self.drill))
        if "warehouses" in self.cards and whs:
            wrows, money, _cur, _days = whs
            items = list(reversed(wrows))
            self._ids["warehouses"] = [w.id for w in items]
            val = (lambda w: w.value) if money else (lambda w: w.units)
            chart, unit = bar_chart([w.name.split(" (")[0] for w in items],
                                    [("Stock", [val(w) for w in items], SINGLE)], money=money,
                                    currency=cur, horizontal=True, font_scale=scale,
                                    fmt_full=full if money else (lambda v: f"{v:,.0f} units"),
                                    on_click=self._click("warehouse", "warehouses"))
            self.cards["warehouses"].set_chart(
                chart, unit, ["Warehouse", f"Value at cost ({cur})" if money else "Units"],
                [[w.name, f"{val(w):,.0f}"] for w in wrows],
                subtitle=("Value at cost · " if money else "Units on hand · ") + unit + " · now",
                clickable=bool(self.drill))

        if todo is not None:
            alerts = {"expired_on_hand", "low_stock"}
            for key, tile in self.todo.items():
                v = getattr(todo, key)
                tile.set(f"{v:,}", alert=key in alerts and bool(v))

    def set_presenting(self, on: bool) -> None:
        self.presenting = on
        self.content.setStyleSheet("#CardValue { font-size: 26pt; }" if on else "")

    def pdf_header(self) -> str:
        return f"{self.ctx.company_name} – Overview – {self._print_scope}"


def _ageing_chart(cats, vals, cur, scale, full, on_click=None):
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
                QToolTip.showText(QCursor.pos(), f"{_c}\n{full(float(_v))}"
                                  + ("\nClick to see who owes it" if on_click else ""))
            else:
                QToolTip.hideText()
        bs.hovered.connect(on_hover)
        if on_click:
            bs.clicked.connect(lambda _i: on_click())
        stacked.append(bs)
    stacked.setBarWidth(0.62)
    chart.addSeries(stacked)
    for ax in axes:
        stacked.attachAxis(ax)
    chart.legend().setVisible(False)
    return chart, unit
