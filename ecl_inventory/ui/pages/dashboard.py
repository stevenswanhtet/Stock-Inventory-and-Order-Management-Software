"""Overview tab of the EOS Dashboard app.

Layout ("classic strip", dashboard-design skill): KPI strip -> net sales by month (bars) with
month to date (line) -> ranked salespeople, products and customers -> money owed, expiring
batches and to-do counts -> stock by warehouse. The selected KPI tile drives the main chart.
Bars are used for amounts and comparisons; the only line is the running total within a month,
where the shape over time is the point. Every bar, row and tile that leads somewhere opens the
matching drill-down tab through ``drill(kind, id)``.
"""
from __future__ import annotations

import datetime as dt
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ...security import Perm
from ...services import analytics, explore, reports
from .. import overview as ov
from ..charts import ORDINAL, SERIES, bar_chart, scale_for
from ..widgets import Page, run_service

RANK_ROWS = 8          # rows per ranked panel; "Table" lists everyone


def span(start: dt.date, end: dt.date, year: bool = False) -> str:
    """'1–6 Dec', '1 Oct – 6 Dec', '1 Dec 2025 – 6 Jan 2026' (year=True adds the year)."""
    y = f" {end.year}" if year else ""
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end.day} {end:%b}{y}"
    if start.year == end.year:
        return f"{start.day} {start:%b} – {end.day} {end:%b}{y}"
    return f"{start.day} {start:%b %Y} – {end.day} {end:%b %Y}"


# Used by the drill-down tabs (explorer.py) ------------------------------------------------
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
    """Overview tab. Filters come from the window."""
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
        self.show_costs = c(Perm.VIEW_COSTS)
        self.show_stock = c(Perm.VIEW_STOCK)
        self.kpi_metric = "net"
        self._ids: dict[str, list] = {}
        self._dept_ids: dict[str, object] = {}
        self._tables: dict[str, tuple[str, list[str], list[list[str]]]] = {}
        self._print_scope = ""
        self._data = None

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("DashContent")
        scroll.setWidget(self.content)
        self.layout_.addWidget(scroll, 1)
        body = QVBoxLayout(self.content)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(16)
        self.headline = QLabel()
        self.headline.setTextFormat(Qt.RichText)
        body.addWidget(self.headline)

        # KPI strip ----------------------------------------------------------------------------
        self.kpis: dict[str, ov.KpiTile] = {}
        strip = QFrame()
        strip.setObjectName("Card")
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(6, 6, 6, 6)
        sl.setSpacing(6)
        specs = []
        if self.show_sales:
            specs += [("net", "Net sales")]
            if self.show_costs:
                specs.append(("margin", "Gross margin"))
            specs += [("invoices", "Invoices"), ("outstanding", "Outstanding")]
        if self.show_stock:
            specs.append(("stock", "Stock at cost" if self.show_costs else "Units in stock"))
        tips = {"net": "Net sales excluding tax. Click to chart it by month.",
                "margin": "Net sales minus the cost of the stock sold. Click to chart it by month.",
                "invoices": "Invoices issued. Click to chart them by month.",
                "outstanding": "Unpaid invoice balances today. Click to see who owes it.",
                "stock": "Stock on hand today. Click for the warehouses."}
        for key, label in specs:
            t = ov.KpiTile(label)
            t.setToolTip(tips[key])
            t.clicked.connect(lambda k=key: self._kpi_clicked(k))
            self.kpis[key] = t
            sl.addWidget(t, 1)
        if specs:
            body.addWidget(strip)

        # Main chart + month to date ------------------------------------------------------------
        if self.show_sales:
            row = QHBoxLayout()
            row.setSpacing(16)
            self.main = ov.Panel()
            self.seg = ov.Segmented([("all", "All"), ("dept", "By department")])
            self.seg.changed.connect(lambda _k: self._draw_main())
            self.main.right.addWidget(self.seg, alignment=Qt.AlignTop)
            self.main.table_button(lambda: self._table("main"))
            self.main_chart = ov.MonthBars()
            self.main.lay.addWidget(self.main_chart, 1)
            self.main_legend = QLabel()
            self.main_legend.setTextFormat(Qt.RichText)
            self.main.lay.addWidget(self.main_legend)
            self.mtd = ov.Panel()
            self.mtd_chart = ov.CumulativeLines()
            self.mtd.lay.addWidget(self.mtd_chart, 1)
            self.mtd_legend = QLabel()
            self.mtd_legend.setTextFormat(Qt.RichText)
            self.mtd.lay.addWidget(self.mtd_legend)
            row.addWidget(self.main, 2)
            row.addWidget(self.mtd, 1)
            body.addLayout(row)

            # Ranked panels
            row = QHBoxLayout()
            row.setSpacing(16)
            self.ranks: dict[str, tuple[ov.Panel, ov.RankList]] = {}
            dims = ([("salesperson", "Salespeople")] if self.show_all else []) + \
                [("product", "Products"), ("customer", "Customers" if self.show_all else "My customers")]
            for dim, label in dims:
                panel = ov.Panel(label)
                panel.table_button(lambda d=dim: self._table(d))
                lst = ov.RankList()
                panel.lay.addWidget(lst)
                panel.lay.addStretch(1)
                self.ranks[dim] = (panel, lst)
                row.addWidget(panel, 1)
            body.addLayout(row)

        # Attention row: money owed, expiring, to do -------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(16)
        self.owed = self.expiry = None
        if self.show_sales:
            self.owed = ov.Panel()
            self.owed_note = QLabel()
            self.owed_note.setTextFormat(Qt.RichText)
            self.owed.right.addWidget(self.owed_note, alignment=Qt.AlignTop)
            self.owed_bar = ov.OwedBar()
            self.owed.lay.addWidget(self.owed_bar)
            self.owed.lay.addStretch(1)
            row.addWidget(self.owed, 1)
        if self.show_stock:
            self.expiry = ov.Panel()
            self.expiry_chip = QLabel()
            self.expiry_chip.setTextFormat(Qt.RichText)
            self.expiry.right.addWidget(self.expiry_chip, alignment=Qt.AlignTop)
            self.expiry_list = ov.ExpiryList()
            self.expiry.lay.addWidget(self.expiry_list)
            self.expiry.lay.addStretch(1)
            row.addWidget(self.expiry, 1)
        self.todo_panel = ov.Panel("To do")
        grid = QGridLayout()
        grid.setSpacing(8)
        self.todo: dict[str, ov.TodoTile] = {}
        todo_specs = []
        if c(Perm.VIEW_SALES_ORDERS):
            todo_specs += [("orders_awaiting_approval", "To approve", "Customer orders waiting for approval"),
                           ("orders_to_pick", "To pick", "Approved orders to pick in the warehouse"),
                           ("orders_to_dispatch", "To dispatch", "Picked orders to dispatch")]
            if c(Perm.CREATE_INVOICES):
                todo_specs.append(("orders_to_invoice", "To invoice", "Dispatched, not invoiced"))
        if c(Perm.VIEW_PURCHASE_ORDERS):
            todo_specs += [("pos_awaiting_approval", "POs to approve", "Purchase orders waiting for approval"),
                           ("pos_to_receive", "POs to receive", "Approved purchase orders not fully received")]
        if self.show_stock:
            todo_specs += [("low_stock", "Low stock", "Products at or below their reorder level"),
                           ("expired_on_hand", "Expired", "Expired batches still in stock")]
        for i, (key, label, tip) in enumerate(todo_specs):
            t = ov.TodoTile(label, tip)
            self.todo[key] = t
            grid.addWidget(t, i // 3, i % 3)
        self.todo_panel.lay.addLayout(grid)
        self.todo_panel.lay.addStretch(1)
        row.addWidget(self.todo_panel, 1)
        body.addLayout(row)

        # Stock by warehouse ----------------------------------------------------------------------
        self.wh_panel = None
        if self.show_stock:
            self.wh_panel = ov.Panel()
            self.wh_panel.table_button(lambda: self._table("warehouse"))
            self.wh_strip = ov.WarehouseStrip()
            self.wh_panel.lay.addWidget(self.wh_strip)
            body.addWidget(self.wh_panel)
        body.addStretch(1)

    # -------------------------------------------------------------------------------- helpers
    def full(self, v) -> str:
        return f"{float(v):,.0f} {self.ctx.currency}"

    def _go(self, kind: str, arg=None) -> None:
        if self.drill:
            self.drill(kind, arg)

    def _kpi_clicked(self, key: str) -> None:
        if key in ("net", "margin", "invoices"):
            self.kpi_metric = key
            for k, t in self.kpis.items():
                t.set_selected(k == key)
            self._draw_main()
        elif key == "outstanding":
            self._go("customer", "owed")
        elif key == "stock":
            self._go("warehouse", None)

    def _table(self, key: str) -> None:
        if key in self._tables:
            ov.show_table(self, *self._tables[key])

    # -------------------------------------------------------------------------------- refresh
    def refresh(self):
        f = self.filters()
        d = run_service(self, analytics.meeting_data, self.ctx.user, f["period_key"],
                        f["department_id"] if self.show_sales else None,
                        f["salesperson_id"] if self.show_all else None, f["start"], f["end"])
        if d is None:
            return
        self._data = d
        todo = run_service(self, reports.dashboard, self.ctx.user)
        tops = {}
        if self.show_sales:
            for dim in ("salesperson", "product", "customer", "department"):
                if dim == "salesperson" and not self.show_all:
                    continue
                b = run_service(self, explore.breakdown, self.ctx.user, dim, f["period_key"], f["start"],
                                f["end"], f["department_id"], f["salesperson_id"] if self.show_all else None)
                tops[dim] = b.rows if b else []
            self._dept_ids = {r.name: explore.row_key(r.id) for r in tops.get("department", [])}
        whs = run_service(self, explore.warehouses, self.ctx.user) if self.show_stock else None
        p = d.period
        cur = d.currency
        self._print_scope = (f"{p.label} ({span(p.start, p.end)} {p.end.year}), {d.scope_label}"
                             if self.show_sales else self.ctx.user.full_name)
        s = ov.SCALE[0]
        self.headline.setText(
            f"<span style='font-size:{13 * s:.1f}pt; color:#0B3D24; font-weight:600'>{p.label}</span>"
            f"<span style='font-size:{11 * s:.1f}pt; color:#5F6B66'>&nbsp; {span(p.start, p.end)} {p.end.year}"
            f" &nbsp;·&nbsp; {d.scope_label}</span>" if self.show_sales else
            f"<span style='font-size:{13 * s:.1f}pt'>Welcome, <b>{self.ctx.user.full_name}</b></span>")
        base = f"vs {span(p.prev_start, p.prev_end, p.prev_end.year != p.end.year)}"
        first = self._first_month(d)

        # KPI tiles
        totals = [sum(d.monthly[n][i] for n in d.departments) for i in range(len(d.months))]
        if "net" in self.kpis:
            self.kpis["net"].set(ov.compact(d.net_sales), cur,
                                 ov.delta_html(d.net_sales, d.prev_net_sales, base))
            self.kpis["net"].bars.set(totals[first:], ov.MONEY, d.month_open)
            self.kpis["net"].setToolTip(f"Net sales excluding tax: {self.full(d.net_sales)}\n"
                                        f"Previous period: {self.full(d.prev_net_sales)}\nClick to chart by month")
        if "margin" in self.kpis:
            mp = d.margin_pct
            self.kpis["margin"].set(ov.compact(d.gross_margin or 0), cur,
                                    f"{mp:.1f}% of sales" if mp is not None else "—")
            self.kpis["margin"].bars.set(d.monthly_margin[first:], ov.MONEY, d.month_open)
        if "invoices" in self.kpis:
            self.kpis["invoices"].set(f"{d.invoice_count:,}", "", p.label.lower())
            self.kpis["invoices"].bars.set(d.monthly_invoices[first:], ov.MONEY, d.month_open)
        if "outstanding" in self.kpis:
            self.kpis["outstanding"].set(
                ov.compact(d.outstanding), cur,
                ov.chip_html(f"{ov.compact(d.overdue)} overdue") if d.overdue_count else "0 overdue")
            self.kpis["outstanding"].bars.setVisible(False)
        if "stock" in self.kpis:
            self.kpis["stock"].set(ov.compact(d.stock_total), cur if d.show_costs else "units",
                                   ov.chip_html(f"{d.expiring_batches} batches") + "&nbsp; expiring"
                                   if d.expiring_batches else "nothing expiring")
            self.kpis["stock"].bars.setVisible(False)
        for k, t in self.kpis.items():
            t.set_selected(k == self.kpi_metric)

        if self.show_sales:
            self._draw_main()
            self._draw_mtd(d)
            self._draw_ranks(tops, p)
            self._draw_owed(d)
        if self.expiry is not None:
            self._draw_expiry(d)
        if todo is not None:
            hot = {"orders_awaiting_approval", "orders_to_pick", "orders_to_dispatch", "orders_to_invoice",
                   "pos_awaiting_approval", "low_stock", "expired_on_hand"}
            total = 0
            for key, tile in self.todo.items():
                v = getattr(todo, key)
                total += v
                tile.set(v, hot=key in hot)
            self.todo_panel.set_big(f"{total:,}", "waiting" if total else "nothing waiting")
        if self.wh_panel is not None and whs:
            self._draw_warehouses(whs)

    def _first_month(self, d) -> int:
        """Skip leading months with no sales at all (before the business used the software)."""
        for i in range(len(d.months)):
            if any(d.monthly[n][i] for n in d.departments) or (d.monthly_invoices and d.monthly_invoices[i]):
                return min(i, max(len(d.months) - 3, 0))
        return max(len(d.months) - 3, 0)

    # -------------------------------------------------------------------------------- panels
    def _draw_main(self) -> None:
        d = self._data
        if d is None or not self.show_sales:
            return
        first = self._first_month(d)
        months = d.months[first:]
        short = [m.split()[0] for m in months]
        cur = d.currency
        metric = self.kpi_metric if self.kpi_metric in ("net", "margin", "invoices") else "net"
        if metric == "margin" and not d.monthly_margin:
            metric = "net"
        self.seg.setVisible(metric == "net" and len(d.departments) > 1)
        n_months = len(months)
        last_label = "so far" if d.month_open else ""
        if metric == "net":
            by_dept = self.seg.value == "dept" and len(d.departments) > 1
            if by_dept:
                series = [(name, d.monthly[name][first:],
                           QColor(SERIES[d.colour_order.index(name) % len(SERIES)])) for name in d.departments]
            else:
                series = [("Net sales", [sum(d.monthly[n][i] for n in d.departments)
                                         for i in range(first, len(d.months))], ov.MONEY)]
            title, money = f"Net sales by month · {cur}", True

            def click(_i: int, si: int) -> None:
                if by_dept and 0 <= si < len(d.departments):
                    self._go("department", self._dept_ids.get(d.departments[si]))
                else:
                    self._go("department", None)
            legend = ("&nbsp;&nbsp;".join(
                f"<span style='color:{c.name()}'>■</span> {n}" for n, _v, c in series) if by_dept else "")
            headers = ["Month"] + [n for n, _v, _c in series] + (["Total"] if by_dept else [])
            rows = [[m] + [f"{float(v[i]):,.0f}" for _n, v, _c in series]
                    + ([f"{sum(float(v[i]) for _n, v, _c in series):,.0f}"] if by_dept else [])
                    for i, m in enumerate(months)]
        elif metric == "margin":
            series = [("Gross margin", d.monthly_margin[first:], ov.MONEY)]
            title, money, click, legend = f"Gross margin by month · {cur}", True, None, ""
            headers = ["Month", f"Gross margin ({cur})"]
            rows = [[m, f"{float(series[0][1][i]):,.0f}"] for i, m in enumerate(months)]
        else:
            series = [("Invoices", d.monthly_invoices[first:], ov.MONEY)]
            title, money, click, legend = "Invoices by month", False, None, ""
            headers = ["Month", "Invoices"]
            rows = [[m, f"{series[0][1][i]:,}"] for i, m in enumerate(months)]
        total = sum(sum(float(x) for x in v) for _n, v, _c in series)
        self.main.title.setText(title)
        self.main.set_big(ov.compact(total) if money else f"{total:,.0f}",
                          f"last {n_months} months" if n_months > 1 else "")
        fmt = self.full if money else (lambda v: f"{v:,.0f} invoices")
        self.main_chart.set(short, months, series, open_last=d.month_open, money=money, fmt=fmt,
                            on_click=click if self.drill else None)
        dashed = (f"<span style='color:#01713E'>┆</span> {months[-1].split()[0]} {last_label}"
                  if last_label else "")
        self.main_legend.setText(f"<span style='color:#46514b; font-size:{9 * ov.SCALE[0]:.1f}pt'>"
                                 + "&nbsp;&nbsp;&nbsp;".join(x for x in (legend, dashed) if x) + "</span>")
        self._tables["main"] = (title.split(" · ")[0], headers, rows)

    def _draw_mtd(self, d) -> None:
        end = d.period.end
        days = (analytics._month_end(end) - analytics._month_start(end)).days + 1
        open_ = d.month_open
        self.mtd.title.setText(f"{'Month to date' if open_ else d.mtd_label + ' by day'} · {d.currency}")
        now = float(d.mtd[-1]) if d.mtd else 0.0
        same_day = float(d.mtd_prev[min(len(d.mtd), len(d.mtd_prev)) - 1]) if d.mtd_prev and d.mtd else 0.0
        self.mtd.set_big(ov.compact(now), f"vs {ov.compact(same_day)} by {min(len(d.mtd), len(d.mtd_prev))} "
                                          f"{d.mtd_prev_label[:3]}" if d.mtd_prev else "")
        self.mtd_chart.set(d.mtd, d.mtd_prev, days, d.mtd_label, d.mtd_prev_label, self.full)
        self.mtd_legend.setText(
            f"<span style='color:#46514b; font-size:{9 * ov.SCALE[0]:.1f}pt'>"
            f"<span style='color:#01713E'>━</span> {d.mtd_label}&nbsp;&nbsp;&nbsp;"
            f"<span style='color:#9aa39e'>╍</span> {d.mtd_prev_label}</span>")

    def _draw_ranks(self, tops, p) -> None:
        cur = self.ctx.currency
        cols = ("Name", f"{span(p.start, p.end)} · vs "
                        f"{span(p.prev_start, p.prev_end, p.prev_end.year != p.end.year)}")
        for dim, (panel, lst) in self.ranks.items():
            rows = [r for r in tops.get(dim, []) if r.net > 0 or r.prev > 0]
            rows.sort(key=lambda r: (r.net, r.prev), reverse=True)
            shown = rows[:RANK_ROWS]
            self._ids[dim] = [explore.row_key(r.id) for r in shown]
            active = sum(1 for r in rows if r.net > 0)
            panel.title.setText(f"{panel.title.text().split(' · ')[0]} · {cur}")
            panel.set_big(f"{active:,}", f"top {len(shown)} shown" if len(rows) > RANK_ROWS else "")
            lst.set([(r.name, r.net, r.prev) for r in shown], cols, self.full,
                    on_click=(lambda i, dm=dim: self._go(dm, self._ids[dm][i])) if self.drill else None)
            total = sum(float(r.net) for r in rows) or 1
            self._tables[dim] = (panel.title.text().split(" · ")[0],
                                 ["Name", f"Net sales ({cur})", "Previous period", "Share"],
                                 [[r.name, f"{float(r.net):,.0f}", f"{float(r.prev):,.0f}",
                                   f"{float(r.net) / total * 100:.1f}%"] for r in rows])
        # keep the three panels the same height
        n = max((lst.count for _p, lst in self.ranks.values()), default=0)
        for _p, lst in self.ranks.values():
            lst.setMinimumHeight(int(lst.row_h() * n + lst.header_h() + 4))
        if self._ids.get("product"):
            self._ids["products"] = self._ids["product"]

    def _draw_owed(self, d) -> None:
        self.owed.title.setText(f"Money owed · {d.currency}")
        self.owed.set_big(ov.compact(d.outstanding))
        self.owed_note.setText(ov.chip_html(f"{ov.compact(d.overdue)} overdue · {d.overdue_count} inv.")
                               if d.overdue_count else
                               "<span style='color:#66706a'>nothing overdue</span>")
        self.owed_bar.set(d.ageing, self.full, (lambda: self._go("customer", "owed")) if self.drill else None)

    def _draw_expiry(self, d) -> None:
        days = self.ctx.expiry_warning_days
        self.expiry.title.setText(f"Expiring within {days} days")
        n = d.expiring_batches
        self.expiry.set_big(f"{n:,} batch{'es' if n != 1 else ''}" if n else "None")
        self.expiry_chip.setText(ov.chip_html(f"{ov.compact(d.expiring_value)} {d.currency} at cost")
                                 if n and d.show_costs else "")
        self.expiry_list.set(d.expiring[:5],
                             (lambda i: self._go("warehouse", d.expiring[i].warehouse_id)) if self.drill else None)

    def _draw_warehouses(self, whs) -> None:
        wrows, money, cur, _days = whs
        val = (lambda w: float(w.value)) if money else (lambda w: float(w.units))
        total = sum(val(w) for w in wrows)
        self.wh_panel.title.setText("Stock by warehouse · " + (f"at cost, {cur}" if money else "units"))
        self.wh_panel.set_big(ov.compact(total))
        self._ids["warehouses"] = [w.id for w in wrows]
        items = [(w.name.split(" - ", 1)[-1].replace(" (official)", ""), val(w), w.expiring_batches,
                  f"{w.name}\n" + (f"{float(w.value):,.0f} {cur} at cost\n" if money else "")
                  + f"{w.units:,} units in {w.products} products"
                  + (f"\n{w.expiring_batches} batch(es) expiring soon" if w.expiring_batches else "")
                  + ("\nClick for details" if self.drill else ""))
                 for w in wrows]
        self.wh_strip.set(items, (lambda i: self._go("warehouse", self._ids["warehouses"][i]))
                          if self.drill else None)
        self._tables["warehouse"] = ("Stock by warehouse",
                                     ["Warehouse", f"Value at cost ({cur})" if money else "Units",
                                      "Products", "Expiring batches"],
                                     [[w.name, f"{val(w):,.0f}", f"{w.products}", f"{w.expiring_batches}"]
                                      for w in wrows])

    # -------------------------------------------------------------------------------- meeting tools
    def set_presenting(self, on: bool) -> None:
        self.presenting = on
        ov.SCALE[0] = 1.25 if on else 1.0
        for w in self.content.findChildren(QWidget):
            if hasattr(w, "restyle"):
                w.restyle()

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
