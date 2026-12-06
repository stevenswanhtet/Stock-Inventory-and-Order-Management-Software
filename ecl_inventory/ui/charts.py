"""Chart building blocks (Qt Charts) used by the meeting dashboard.

Colour rules (validated with the dataviz palette checker):
* categorical identity (departments): fixed slot order, colour follows the entity;
* a single ranked series (products, salespeople, warehouses): one colour for every bar;
* ordered buckets (receivables age): one-hue ordinal ramp, light -> dark.
Every chart has hover tooltips with the exact value and a "Table" button with the numbers.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Callable, Sequence

from PySide6.QtCharts import (QAbstractBarSeries, QBarCategoryAxis, QBarSeries, QBarSet, QChart,
                              QChartView, QHorizontalBarSeries, QPieSeries, QStackedBarSeries,
                              QValueAxis)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QStackedLayout,
                               QToolTip, QVBoxLayout, QWidget)

# Categorical slots, in fixed order (identity follows the entity, never its rank).
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SINGLE = SERIES[0]
ORDINAL = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]
TEXT = QColor("#191919")
TEXT2 = QColor("#666666")
GRID = QColor("#E8EDEA")


def scale_for(values: Sequence[float], money: bool, currency: str) -> tuple[float, str]:
    """Pick a readable unit: MMK millions / thousands, or plain units."""
    top = max((abs(float(v)) for v in values), default=0)
    if not money:
        return 1.0, "units"
    if top >= 1_000_000:
        return 1_000_000.0, f"{currency} (millions)"
    if top >= 10_000:
        return 1_000.0, f"{currency} (thousands)"
    return 1.0, currency


def nice_axis(top: float, ticks: int = 4) -> tuple[float, float]:
    """Round axis maximum and step (1, 2, 2.5, 5 x 10^n) so tick labels are clean."""
    import math
    if top <= 0:
        return 1.0, 0.25
    raw = top / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    return math.ceil(top / step - 1e-9) * step, step


def label_decimals(top: float) -> int:
    return 0 if top >= 100 else 1 if top >= 1 else 2


def _font(size: float, bold: bool = False) -> QFont:
    f = QFont()
    f.setPointSizeF(size * 1.12)          # charts read a little larger than body text
    f.setBold(bold)
    return f


def _short(text: str, n: int = 30) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def bar_chart(categories: list[str], series: list[tuple[str, list, str]], *, money: bool,
              currency: str, horizontal: bool = False, stacked: bool = False,
              value_labels: bool = True, font_scale: float = 1.0,
              fmt_full: Callable[[float], str] | None = None,
              on_click: Callable[[int, int], None] | None = None) -> tuple[QChart, str]:
    """Build a bar chart. ``series`` = [(name, values, hex colour)]. Returns (chart, unit).

    ``on_click(category_index, series_index)`` is called when a bar is clicked."""
    flat = [float(v) for _n, vals, _c in series for v in vals]
    if stacked:
        flat = [sum(float(vals[i]) for _n, vals, _c in series) for i in range(len(categories))]
    div, unit = scale_for(flat, money, currency)
    fmt_full = fmt_full or (lambda v: f"{v:,.0f}")

    chart = QChart()
    chart.setBackgroundVisible(False)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setMargins(QMargins(2, 2, 8, 2))
    chart.setAnimationOptions(QChart.NoAnimation)
    if horizontal:
        s = QHorizontalBarSeries()
    elif stacked:
        s = QStackedBarSeries()
    else:
        s = QBarSeries()
    s.setBarWidth(0.62 if not horizontal else 0.68)
    top = max(flat, default=0) / div
    dec = label_decimals(top)
    cats = [_short(c) for c in categories]
    hint = "\nClick for details" if on_click else ""
    for si, (name, values, colour) in enumerate(series):
        bs = QBarSet(name)
        for v in values:
            bs.append(round(float(v) / div, dec))
        bs.setColor(QColor(colour))
        pen = QPen(QColor("#ffffff"))
        pen.setWidthF(2.0 if stacked else 0.0)   # 2px surface gap between stacked segments
        bs.setPen(pen if stacked else QPen(Qt.NoPen))
        bs.setLabelColor(TEXT)
        bs.setLabelFont(_font(8 * font_scale))

        def on_hover(state: bool, index: int, _bs=bs, _vals=values, _name=name) -> None:
            if state and 0 <= index < len(categories):
                label = categories[index] + (f" · {_name}" if len(series) > 1 else "")
                QToolTip.showText(QCursor.pos(), f"{label}\n{fmt_full(float(_vals[index]))}{hint}")
            else:
                QToolTip.hideText()
        bs.hovered.connect(on_hover)
        if on_click:
            bs.clicked.connect(lambda index, _si=si: on_click(index, _si))
        s.append(bs)
    if value_labels and not stacked:
        s.setLabelsVisible(True)
        s.setLabelsPosition(QAbstractBarSeries.LabelsOutsideEnd)
        s.setLabelsPrecision(12)          # values are pre-rounded to a consistent precision
    chart.addSeries(s)

    cat_axis = QBarCategoryAxis()
    cat_axis.append(cats)
    cat_axis.setGridLineVisible(False)
    cat_axis.setTruncateLabels(False)
    cat_axis.setLineVisible(False)
    cat_axis.setLabelsColor(TEXT2)
    cat_axis.setLabelsFont(_font(8.5 * font_scale))
    val_axis = QValueAxis()
    vmax, step = nice_axis(top * (1.15 if value_labels and not stacked else 1.0))
    val_axis.setRange(0, vmax)
    val_axis.setTickCount(int(round(vmax / step)) + 1)
    val_axis.setLabelFormat("%.0f" if step >= 1 else "%.1f" if step * 10 % 1 == 0 else "%.2f")
    val_axis.setGridLineColor(GRID)
    val_axis.setLineVisible(False)
    val_axis.setLabelsColor(TEXT2)
    val_axis.setLabelsFont(_font(8 * font_scale))
    if horizontal:
        chart.addAxis(cat_axis, Qt.AlignLeft)
        chart.addAxis(val_axis, Qt.AlignBottom)
    else:
        chart.addAxis(cat_axis, Qt.AlignBottom)
        chart.addAxis(val_axis, Qt.AlignLeft)
    s.attachAxis(cat_axis)
    s.attachAxis(val_axis)

    legend = chart.legend()
    legend.setVisible(len(series) > 1)
    legend.setAlignment(Qt.AlignTop)
    legend.setFont(_font(9 * font_scale))
    legend.setLabelColor(TEXT)
    return chart, unit


OTHER = "#9AA5A0"        # neutral grey for the folded "Other" slice
PIE_SLICES = 8           # named slices; more than this fold into "Other" (see the Table)


def pie_items(rows: list[tuple[object, str, float]]) -> list[tuple[object, str, float]]:
    """(key, name, value) largest first -> at most PIE_SLICES named slices plus one
    "Other (n)" slice with key None, so the chart stays readable with hundreds of items."""
    rows = [r for r in rows if r[2] > 0]
    if len(rows) <= PIE_SLICES + 1:
        return rows
    rest = rows[PIE_SLICES:]
    return rows[:PIE_SLICES] + [(None, f"Other ({len(rest)})", sum(v for _k, _n, v in rest))]


def pie_chart(items: list[tuple[object, str, float]], *, font_scale: float = 1.0,
              fmt_full: Callable[[float], str] | None = None,
              on_click: Callable[[int], None] | None = None) -> QChart:
    """Donut chart of shares. ``items`` = [(key, name, value)], largest first.

    Colours come from the fixed categorical slots, given out in alphabetical order of the
    names shown, so a name keeps its colour however the ranking moves. The legend names
    every slice with its share; hovering shows the exact value."""
    fmt_full = fmt_full or (lambda v: f"{v:,.0f}")
    total = sum(float(v) for _k, _n, v in items) or 1.0
    named = sorted(n for k, n, _v in items if k is not None)
    colour = {n: SERIES[i % len(SERIES)] for i, n in enumerate(named)}
    chart = QChart()
    chart.setBackgroundVisible(False)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setMargins(QMargins(0, 0, 0, 0))
    chart.setAnimationOptions(QChart.NoAnimation)
    series = QPieSeries()
    series.setHoleSize(0.5)
    series.setPieSize(0.88)
    hint = "\nClick for details" if on_click else ""
    for i, (_key, name, value) in enumerate(items):
        share = float(value) / total * 100
        sl = series.append(f"{_short(name, 34)}  {share:.0f}%", float(value))
        sl.setColor(QColor(colour.get(name, OTHER)))
        sl.setBorderColor(QColor("#ffffff"))          # 2px surface gap between slices
        sl.setBorderWidth(2)
        sl.setLabelVisible(False)

        def on_hover(state: bool, _sl=sl, _n=name, _v=value, _s=share) -> None:
            _sl.setExploded(state)
            _sl.setExplodeDistanceFactor(0.04)
            if state:
                QToolTip.showText(QCursor.pos(), f"{_n}\n{fmt_full(float(_v))} · {_s:.1f}%{hint}")
            else:
                QToolTip.hideText()
        sl.hovered.connect(on_hover)
        if on_click:
            sl.clicked.connect(lambda _i=i: on_click(_i))
    chart.addSeries(series)
    legend = chart.legend()
    legend.setVisible(True)
    legend.setAlignment(Qt.AlignRight)
    legend.setFont(_font(8.5 * font_scale))
    legend.setLabelColor(TEXT)
    legend.setMarkerShape(legend.MarkerShape.MarkerShapeCircle)
    return chart


class ChartCard(QFrame):
    """A titled panel holding a chart, its unit, a 'Table' button and an empty state."""

    def __init__(self, title: str, subtitle: str = "", min_height: int = 280):
        super().__init__()
        self.setObjectName("Card")
        self.title_text = title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 8)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = QLabel(title)
        self.title.setStyleSheet("font-weight: 600; font-size: 12pt; color: #0B3D24;")
        self.sub = QLabel(subtitle)
        self.sub.setObjectName("Hint")
        titles.addWidget(self.title)
        titles.addWidget(self.sub)
        head.addLayout(titles, 1)
        self.table_btn = QPushButton("Table")
        self.table_btn.setToolTip("Show the numbers behind this chart")
        self.table_btn.setProperty("screen_only", True)
        self.table_btn.clicked.connect(self._show_table)
        head.addWidget(self.table_btn, alignment=Qt.AlignTop)
        lay.addLayout(head)
        self.stack_holder = QWidget()
        self.stack = QStackedLayout(self.stack_holder)
        self.view = QChartView()
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setMinimumHeight(min_height)
        self.view.setStyleSheet("background: transparent; border: none;")
        self.empty = QLabel("No data for this period")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("Hint")
        self.stack.addWidget(self.view)
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack_holder, 1)
        self._rows: list[list[str]] = []
        self._headers: list[str] = []

    def set_chart(self, chart: QChart | None, unit: str, headers: list[str], rows: list[list[str]],
                  subtitle: str | None = None, clickable: bool = False) -> None:
        self._headers, self._rows = headers, rows
        self.view.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
        if subtitle is not None:
            self.sub.setText(subtitle)
        else:
            self.sub.setText(unit)
        if chart is None or not rows:
            self.stack.setCurrentWidget(self.empty)
            self.table_btn.setEnabled(False)
            return
        old = self.view.chart()
        self.view.setChart(chart)
        if old is not None and old is not chart:
            old.deleteLater()
        self.stack.setCurrentWidget(self.view)
        self.table_btn.setEnabled(True)

    def _show_table(self) -> None:
        from .widgets import Column, DataTable, primary_button
        dlg = QDialog(self)
        dlg.setWindowTitle(self.title_text)
        dlg.resize(560, 420)
        lay = QVBoxLayout(dlg)
        t = DataTable([Column(h, align_right=i > 0, stretch=i == 0) for i, h in enumerate(self._headers)])
        t.set_rows([(i, r) for i, r in enumerate(self._rows)])
        lay.addWidget(t)
        bar = QHBoxLayout()
        export = QPushButton("Export CSV")
        export.clicked.connect(lambda: t.export_csv(dlg, f"{self.title_text.lower().replace(' ', '_')}.csv"))
        close = primary_button("Close")
        close.clicked.connect(dlg.accept)
        bar.addWidget(export)
        bar.addStretch(1)
        bar.addWidget(close)
        lay.addLayout(bar)
        dlg.exec()


def money_rows(items: list[tuple[str, Decimal]], fmt: Callable[[float], str]) -> list[list[str]]:
    return [[name, fmt(float(v))] for name, v in items]
