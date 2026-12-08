"""Painted building blocks for the EOS Dashboard Overview ("classic strip" layout).

Design rules (dashboard-design skill):
* colour follows the entity: money is the brand green, departments keep their fixed colours;
  warm colours only where something needs attention (overdue, expiring);
* bars are pastel with a solid cap; an unfinished month is drawn dashed; the previous period is
  a grey dashed line;
* compact numbers truncate, never round up (999,999 is 999k, not 1M); exact values are in the
  tooltips; "—" means no data, never a fake 0%;
* every row, bar and tile that leads somewhere is clickable (drill-through).
"""
from __future__ import annotations

import math
from typing import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QToolTip, QVBoxLayout, QWidget)


# Categorical slots, in fixed order (colour follows the entity, never its rank).
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def nice_axis(top: float, ticks: int = 4) -> tuple[float, float]:
    """Round axis maximum and step (1, 2, 2.5, 5 x 10^n) so tick labels are clean."""
    if top <= 0:
        return 1.0, 0.25
    raw = top / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    return math.ceil(top / step - 1e-9) * step, step

MONEY = QColor("#01713E")
INK = QColor("#17201b")
INK2 = QColor("#46514b")
MUTED = QColor("#66706a")
LINE = QColor(0, 0, 0, 22)
SOFT = QColor("#f0f2f1")
UP = QColor("#0f7f57")
DOWN = QColor("#d23f45")
WARN = QColor("#c98a00")
WARN_INK = QColor("#7a5200")
PREV = QColor("#9aa39e")
# money owed by age: calm -> problem (intensity grows toward the problem)
AGE = [QColor("#c9ddd2"), QColor("#e9c46a"), QColor("#dd9a2b"), QColor("#cf6a28"), QColor("#b4232b")]

SCALE = [1.0]          # presentation mode makes every painted font larger


def font(pt: float, weight: int = 400) -> QFont:
    f = QFont()
    f.setPointSizeF(pt * SCALE[0])
    f.setWeight(QFont.Weight(weight))
    return f


def alpha(c: QColor, a: int) -> QColor:
    x = QColor(c)
    x.setAlpha(a)
    return x


def compact(v: float) -> str:
    """1.35M, 405k, 812 — truncated, never rounded up."""
    v = float(v)
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e6:
        s = f"{math.floor(a / 1e4) / 100:.2f}".rstrip("0").rstrip(".")
        return f"{sign}{s}M"
    if a >= 1e3:
        return f"{sign}{math.floor(a / 1e3)}k"
    return f"{sign}{a:,.0f}"


def delta(cur: float, prev: float) -> tuple[str, QColor]:
    """Change vs the previous period: '▲ 12%', '▲ 3.4×', or '—' with no base."""
    cur, prev = float(cur), float(prev)
    if prev <= 0:
        return "—", MUTED
    if cur <= 0:
        return f"was {compact(prev)}", MUTED
    r = (cur - prev) / prev * 100
    if r > 999:
        return f"▲ {cur / prev:.1f}×", UP
    if abs(r) < 0.5:
        return "0%", MUTED
    return (f"▲ {r:.0f}%", UP) if r > 0 else (f"▼ {abs(r):.0f}%", DOWN)


def show_table(parent: QWidget, title: str, headers: list[str], rows: list[list[str]]) -> None:
    """The numbers behind a panel, with CSV export."""
    from .widgets import Column, DataTable, primary_button
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.resize(620, 460)
    lay = QVBoxLayout(dlg)
    t = DataTable([Column(h, align_right=i > 0, stretch=i == 0) for i, h in enumerate(headers)])
    t.set_rows([(i, r) for i, r in enumerate(rows)])
    lay.addWidget(t)
    bar = QHBoxLayout()
    export = QPushButton("Export CSV")
    export.clicked.connect(lambda: t.export_csv(dlg, f"{title.lower().replace(' ', '_')}.csv"))
    close = primary_button("Close")
    close.clicked.connect(dlg.accept)
    bar.addWidget(export)
    bar.addStretch(1)
    bar.addWidget(close)
    lay.addLayout(bar)
    dlg.exec()


# --------------------------------------------------------------------------------- panels
class Panel(QFrame):
    """White card: small grey title, big number (+ quiet note), optional right-hand widgets."""

    def __init__(self, title: str = ""):
        super().__init__()
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(18, 14, 18, 14)
        self.lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = QLabel(title)
        self.big = QLabel("")
        self.big.setTextFormat(Qt.RichText)
        titles.addWidget(self.title)
        titles.addWidget(self.big)
        head.addLayout(titles, 1)
        self.right = QHBoxLayout()
        self.right.setSpacing(8)
        head.addLayout(self.right)
        self.lay.addLayout(head)
        self.restyle()

    def restyle(self) -> None:
        s = SCALE[0]
        self.title.setStyleSheet(f"color:#66706a; font-size:{10 * s:.1f}pt;")
        self.big.setStyleSheet(f"color:#17201b; font-size:{17 * s:.1f}pt; font-weight:600;")

    def set_big(self, value: str, note: str = "") -> None:
        n = (f"<span style='font-size:{10 * SCALE[0]:.1f}pt; font-weight:400; color:#66706a'>"
             f"&nbsp;{note}</span>") if note else ""
        self.big.setText(value + n)

    def table_button(self, on_click: Callable[[], None]) -> QPushButton:
        b = QPushButton("Table")
        b.setToolTip("The numbers behind this panel, with CSV export")
        b.setProperty("screen_only", True)
        b.setCursor(Qt.PointingHandCursor)
        b.setStyleSheet("QPushButton { padding: 3px 10px; }")
        b.clicked.connect(on_click)
        self.right.addWidget(b, alignment=Qt.AlignTop)
        return b


class Segmented(QFrame):
    """Two or three choices in a soft pill ('All | By department')."""
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]]):
        super().__init__()
        self.setStyleSheet("Segmented, QFrame#Seg { background:#f0f2f1; border-radius:9px; }")
        self.setObjectName("Seg")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        for key, label in options:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("screen_only", False)
            b.clicked.connect(lambda _c=False, k=key: self.set(k, emit=True))
            lay.addWidget(b)
            self.buttons[key] = b
        self.value = options[0][0]
        self.set(self.value)

    def set(self, key: str, emit: bool = False) -> None:
        self.value = key
        for k, b in self.buttons.items():
            on = k == key
            b.setChecked(on)
            b.setStyleSheet(
                "QPushButton { border:none; border-radius:7px; padding:4px 12px; "
                + ("background:white; color:#17201b; font-weight:500; }" if on
                   else "background:transparent; color:#46514b; }"))
        if emit:
            self.changed.emit(key)


# ---------------------------------------------------------------------------------- KPI strip
class MiniBars(QWidget):
    def __init__(self):
        super().__init__()
        self.values: list[float] = []
        self.colour = MONEY
        self.open_last = False
        self.setFixedHeight(30)

    def set(self, values: Sequence[float], colour: QColor, open_last: bool) -> None:
        self.values, self.colour, self.open_last = [float(v) for v in values], colour, open_last
        self.update()

    def paintEvent(self, _e):  # noqa: N802
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n, w, h = len(self.values), self.width(), self.height()
        gap = 3
        bw = max(2.0, (w - gap * (n - 1)) / n)
        top = max(max(self.values), 1)
        for i, v in enumerate(self.values):
            bh = max(1.5, v / top * (h - 2))
            r = QRectF(i * (bw + gap), h - bh, bw, bh)
            last = self.open_last and i == n - 1
            p.setPen(QPen(self.colour, 1, Qt.DashLine) if last else Qt.NoPen)
            p.setBrush(alpha(self.colour, 70 if last else 215))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, 0), 1.5, 1.5)


class KpiTile(QFrame):
    """Label, big number with unit, change with a one-word baseline, mini bars or a chip."""
    clicked = Signal()

    def __init__(self, label: str):
        super().__init__()
        self.setObjectName("Kpi")
        self.setCursor(Qt.PointingHandCursor)
        self.selected = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        self.label = QLabel(label)
        self.value = QLabel("—")
        self.value.setTextFormat(Qt.RichText)
        self.note = QLabel("")
        self.note.setTextFormat(Qt.RichText)
        self.bars = MiniBars()
        for w in (self.label, self.value, self.note, self.bars):
            lay.addWidget(w)
        lay.addStretch(1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.restyle()

    def restyle(self) -> None:
        s = SCALE[0]
        sel = self.selected
        self.setStyleSheet(
            "#Kpi { border-radius: 11px; "
            + ("background: rgba(1,113,62,15); border: 1px solid rgba(1,113,62,60); }" if sel
               else "background: transparent; border: 1px solid transparent; }")
            + "#Kpi:hover { background: rgba(240,242,241,200); }" * (not sel))
        self.label.setStyleSheet(f"color:{'#17201b' if sel else '#46514b'}; font-size:{10 * s:.1f}pt;"
                                 f"{' font-weight:600;' if sel else ''}")
        self.value.setStyleSheet(f"color:{'#17201b' if sel else '#46514b'}; font-size:{21 * s:.1f}pt;"
                                 " font-weight:600;")
        self.note.setStyleSheet(f"color:#66706a; font-size:{9.5 * s:.1f}pt;")

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.restyle()

    def set(self, value: str, unit: str = "", note: str = "") -> None:
        u = (f"<span style='font-size:{10 * SCALE[0]:.1f}pt; font-weight:400; color:#66706a'>"
             f"&nbsp;{unit}</span>") if unit else ""
        self.value.setText(value + u)
        self.note.setText(note)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


def delta_html(cur: float, prev: float, base: str) -> str:
    text, colour = delta(cur, prev)
    return (f"<span style='color:{colour.name()}; font-weight:600'>{text}</span>"
            f"&nbsp; <span style='color:#66706a'>{base}</span>")


def chip_html(text: str, hot: bool = True) -> str:
    bg, ink = ("rgba(201,138,0,40)", "#7a5200") if hot else ("#f0f2f1", "#46514b")
    return (f"<span style='background:{bg}; color:{ink}; font-weight:600'>&nbsp;{'⚠ ' if hot else ''}"
            f"{text}&nbsp;</span>")


# ----------------------------------------------------------------------------- chart base
class _Chart(QWidget):
    """Shared plot frame: horizontal grid with compact labels on the right."""

    def __init__(self, min_h: int = 260):
        super().__init__()
        self.setMinimumHeight(min_h)
        self.setMouseTracking(True)
        self.hover = -1

    def plot_rect(self) -> QRectF:
        fm = QFontMetrics(font(8.5))
        return QRectF(6, 10, self.width() - 16 - fm.horizontalAdvance("8.88M"), self.height() - 34)

    def draw_grid(self, p: QPainter, r: QRectF, top: float, step: float, money: bool = True) -> None:
        p.setFont(font(8.5))
        v = 0.0
        while v <= top + 1e-9:
            y = r.bottom() - v / top * r.height()
            p.setPen(QPen(LINE if v else alpha(INK, 40), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(MUTED)
            p.drawText(QRectF(r.right() + 6, y - 9, 60, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       compact(v) if money else f"{v:,.0f}")
            v += step

    def leaveEvent(self, _e):  # noqa: N802
        self.hover = -1
        QToolTip.hideText()
        self.update()


class MonthBars(_Chart):
    """Bars by month: pastel with a solid cap; stacked by series; unfinished month dashed."""

    def __init__(self):
        super().__init__(270)
        self.labels: list[str] = []
        self.full_labels: list[str] = []
        self.series: list[tuple[str, list[float], QColor]] = []
        self.open_last = False
        self.money = True
        self.fmt: Callable[[float], str] = lambda v: f"{v:,.0f}"
        self.on_click: Callable[[int, int], None] | None = None

    def set(self, labels, full_labels, series, *, open_last: bool, money: bool, fmt, on_click=None):
        self.labels, self.full_labels = list(labels), list(full_labels)
        self.series = [(n, [float(x) for x in v], c) for n, v, c in series]
        self.open_last, self.money, self.fmt, self.on_click = open_last, money, fmt, on_click
        self.setCursor(Qt.PointingHandCursor if on_click else Qt.ArrowCursor)
        self.update()

    def _geom(self):
        r = self.plot_rect()
        n = max(len(self.labels), 1)
        slot = r.width() / n
        return r, slot, min(slot * 0.62, 70)

    def _totals(self) -> list[float]:
        return [sum(s[1][i] for s in self.series) for i in range(len(self.labels))]

    def paintEvent(self, _e):  # noqa: N802
        if not self.labels:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r, slot, bw = self._geom()
        top, step = nice_axis(max(self._totals() + [0]) or 1)
        self.draw_grid(p, r, top, step, self.money)
        n = len(self.labels)
        for i in range(n):
            x = r.left() + slot * i + (slot - bw) / 2
            base = r.bottom()
            last_open = self.open_last and i == n - 1
            hov = i == self.hover
            for _name, vals, colour in self.series:
                v = vals[i]
                if v <= 0:
                    continue
                h = v / top * r.height()
                rect = QRectF(x, base - h, bw, h)
                if last_open:
                    p.setPen(QPen(colour, 1.2, Qt.DashLine))
                    p.setBrush(alpha(colour, 40 if not hov else 70))
                    p.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, 0), 3, 3)
                else:
                    p.setPen(Qt.NoPen)
                    p.setBrush(alpha(colour, 95 if hov else 58))
                    p.drawRect(rect)
                    p.setBrush(colour)
                    p.drawRoundedRect(QRectF(x, base - h, bw, min(4.0, h)), 2, 2)
                base -= h + (2 if len(self.series) > 1 else 0)
            p.setFont(font(8.5, 600 if hov or last_open else 400))
            p.setPen(MONEY if last_open else (INK if hov else MUTED))
            p.drawText(QRectF(r.left() + slot * i, r.bottom() + 4, slot, 20), Qt.AlignCenter,
                       self.labels[i])

    def _index_at(self, x: float) -> int:
        r, slot, _bw = self._geom()
        i = int((x - r.left()) // slot) if slot else -1
        return i if 0 <= i < len(self.labels) and r.left() <= x <= r.right() else -1

    def _series_at(self, i: int, y: float) -> int:
        r, _slot, _bw = self._geom()
        top, _ = nice_axis(max(self._totals() + [0]) or 1)
        base = r.bottom()
        for si, (_n, vals, _c) in enumerate(self.series):
            h = vals[i] / top * r.height() if vals[i] > 0 else 0
            if base - h - 1 <= y <= base + 1:
                return si
            base -= h + (2 if len(self.series) > 1 else 0)
        return -1

    def mouseMoveEvent(self, e):  # noqa: N802
        i = self._index_at(e.position().x())
        if i != self.hover:
            self.hover = i
            self.update()
        if i < 0:
            QToolTip.hideText()
            return
        head = self.full_labels[i] + (" (so far)" if self.open_last and i == len(self.labels) - 1 else "")
        lines = [head]
        if len(self.series) > 1:
            lines += [f"{n}: {self.fmt(v[i])}" for n, v, _c in self.series if v[i]]
            lines.append(f"Total: {self.fmt(self._totals()[i])}")
        else:
            lines.append(self.fmt(self.series[0][1][i]))
        if self.on_click:
            lines.append("Click for details")
        QToolTip.showText(QCursor.pos(), "\n".join(lines), self)

    def mousePressEvent(self, e):  # noqa: N802
        i = self._index_at(e.position().x())
        if i >= 0 and self.on_click:
            self.on_click(i, self._series_at(i, e.position().y()))


class CumulativeLines(_Chart):
    """Running total by day: this month solid green, the previous month grey dashed."""

    def __init__(self):
        super().__init__(270)
        self.cur: list[float] = []
        self.prev: list[float] = []
        self.days = 31
        self.cur_name = self.prev_name = ""
        self.fmt: Callable[[float], str] = lambda v: f"{v:,.0f}"

    def set(self, cur, prev, days: int, cur_name: str, prev_name: str, fmt) -> None:
        self.cur, self.prev = [float(v) for v in cur], [float(v) for v in prev]
        self.days, self.cur_name, self.prev_name, self.fmt = max(days, 2), cur_name, prev_name, fmt
        self.update()

    def _x(self, r: QRectF, day: int) -> float:
        return r.left() + (day - 1) / (self.days - 1) * r.width()

    def _path(self, r: QRectF, vals: list[float], top: float) -> QPainterPath:
        path = QPainterPath()
        for i, v in enumerate(vals):
            pt = QPointF(self._x(r, i + 1), r.bottom() - v / top * r.height())
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        return path

    def paintEvent(self, _e):  # noqa: N802
        if not self.cur and not self.prev:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.plot_rect()
        top, step = nice_axis(max(self.cur + self.prev + [0]) or 1)
        self.draw_grid(p, r, top, step)
        p.setFont(font(8.5))
        p.setPen(MUTED)
        for d in (1, 8, 15, 22, 29):
            if d <= self.days:
                x = self._x(r, d)
                p.drawText(QRectF(x - 20, r.bottom() + 4, 40, 20), Qt.AlignCenter, str(d))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(PREV, 1.5, Qt.DashLine))
        p.drawPath(self._path(r, self.prev[: self.days], top))
        p.setPen(QPen(MONEY, 2.2))
        p.drawPath(self._path(r, self.cur, top))
        if self.cur:
            end = QPointF(self._x(r, len(self.cur)), r.bottom() - self.cur[-1] / top * r.height())
            p.setBrush(MONEY)
            p.setPen(QPen(QColor("white"), 1.5))
            p.drawEllipse(end, 4, 4)
        if self.hover > 0:
            x = self._x(r, self.hover)
            p.setPen(QPen(alpha(INK, 60), 1))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))

    def mouseMoveEvent(self, e):  # noqa: N802
        r = self.plot_rect()
        day = round((e.position().x() - r.left()) / r.width() * (self.days - 1)) + 1
        day = min(max(day, 1), self.days)
        if day != self.hover:
            self.hover = day
            self.update()
        lines = [f"Day {day}"]
        if day <= len(self.cur):
            lines.append(f"{self.cur_name}: {self.fmt(self.cur[day - 1])}")
        if day <= len(self.prev):
            lines.append(f"{self.prev_name}: {self.fmt(self.prev[day - 1])}")
        QToolTip.showText(QCursor.pos(), "\n".join(lines), self)


# ---------------------------------------------------------------------------- lists
class _Rows(QWidget):
    """A painted list of clickable rows with hover highlight."""
    ROW = 38

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.hover = -1
        self.on_click: Callable[[int], None] | None = None
        self.count = 0

    def row_h(self) -> float:
        return self.ROW * SCALE[0]

    def resize_rows(self, n: int, extra: int = 0) -> None:
        self.count = n
        self.setMinimumHeight(int(self.row_h() * n + extra))
        self.setCursor(Qt.PointingHandCursor if self.on_click else Qt.ArrowCursor)
        self.update()

    def row_at(self, y: float) -> int:
        i = int((y - self.header_h()) // self.row_h())
        return i if 0 <= i < self.count and y >= self.header_h() else -1

    def header_h(self) -> float:
        return 0

    def tooltip(self, _i: int) -> str:
        return ""

    def mouseMoveEvent(self, e):  # noqa: N802
        i = self.row_at(e.position().y())
        if i != self.hover:
            self.hover = i
            self.update()
        tip = self.tooltip(i) if i >= 0 else ""
        if tip:
            QToolTip.showText(QCursor.pos(), tip, self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, _e):  # noqa: N802
        self.hover = -1
        self.update()

    def mousePressEvent(self, e):  # noqa: N802
        i = self.row_at(e.position().y())
        if i >= 0 and self.on_click:
            self.on_click(i)

    def paint_hover(self, p: QPainter, i: int, y: float) -> None:
        if i == self.hover and self.on_click:
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(SOFT, 230))
            p.drawRoundedRect(QRectF(0, y + 1, self.width(), self.row_h() - 2), 8, 8)


def _elide(p: QPainter, text: str, width: float) -> str:
    return p.fontMetrics().elidedText(text, Qt.ElideRight, int(width))


class RankList(_Rows):
    """Ranked rows: name, bar (share of the leader), value, change vs the previous period."""

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[str, float, float]] = []
        self.cols = ("", "")
        self.fmt: Callable[[float], str] = lambda v: f"{v:,.0f}"

    def header_h(self) -> float:
        return 22 * SCALE[0]

    def set(self, rows, cols: tuple[str, str], fmt, on_click=None, show_delta: bool = True,
            short=None) -> None:
        """rows: (name, value, previous value). Without ``show_delta`` the change column is left
        out (for figures with no previous period, such as stock today)."""
        self.rows = [(n, float(v), float(pv)) for n, v, pv in rows]
        self.cols, self.fmt, self.on_click = cols, fmt, on_click
        self.show_delta = show_delta
        self.short = short or compact
        self.resize_rows(len(self.rows), int(self.header_h()) + 4)

    show_delta = True
    short = staticmethod(compact)

    def tooltip(self, i: int) -> str:
        n, v, pv = self.rows[i]
        prev = f"\nPrevious period: {self.fmt(pv) if pv else '—'}" if self.show_delta else ""
        return f"{n}\n{self.fmt(v)}{prev}" + ("\nClick for details" if self.on_click else "")

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        name_w, bar_w = w * 0.40, w * 0.28
        val_w = w * 0.15 if self.show_delta else w - name_w - bar_w - 10
        p.setFont(font(8.5))
        p.setPen(MUTED)
        p.drawText(QRectF(10, 0, name_w, self.header_h()), Qt.AlignLeft | Qt.AlignVCenter, self.cols[0])
        p.drawText(QRectF(w * 0.4, 0, w * 0.6 - 10, self.header_h()), Qt.AlignRight | Qt.AlignVCenter,
                   self.cols[1])
        if not self.rows:
            return
        lead = max(r[1] for r in self.rows) or 1
        rh = self.row_h()
        for i, (name, v, pv) in enumerate(self.rows):
            y = self.header_h() + i * rh
            self.paint_hover(p, i, y)
            p.setFont(font(10))
            p.setPen(INK)
            p.drawText(QRectF(10, y, name_w - 16, rh), Qt.AlignLeft | Qt.AlignVCenter,
                       _elide(p, name, name_w - 16))
            if v > 0:
                bl = max(3.0, v / lead * (bar_w - 6))
                bar = QRectF(name_w, y + rh / 2 - 7 * SCALE[0], bl, 14 * SCALE[0])
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(MONEY, 92 if i == self.hover else 56))
                p.drawRoundedRect(bar, 4, 4)
                p.setBrush(MONEY)
                p.drawRoundedRect(QRectF(bar.right() - 3, bar.top(), 3, bar.height()), 1.5, 1.5)
            p.setPen(INK if v > 0 else MUTED)
            p.drawText(QRectF(name_w + bar_w, y, val_w, rh), Qt.AlignRight | Qt.AlignVCenter,
                       self.short(v) if v > 0 else "—")
            if not self.show_delta:
                continue
            text, colour = delta(v, pv)
            p.setFont(font(9, 600 if colour != MUTED else 400))
            p.setPen(colour)
            p.drawText(QRectF(name_w + bar_w + val_w, y, w - (name_w + bar_w + val_w) - 10, rh),
                       Qt.AlignRight | Qt.AlignVCenter, text)


class ExpiryList(_Rows):
    """Batches expiring soon: product, batch · warehouse, quantity, days-left chip."""

    def __init__(self):
        super().__init__()
        self.rows: list = []

    def set(self, rows, on_click=None) -> None:
        self.rows, self.on_click = list(rows), on_click
        self.resize_rows(len(self.rows), 4)

    def tooltip(self, i: int) -> str:
        e = self.rows[i]
        return (f"{e.product}\nBatch {e.batch_no} at {e.warehouse}\n{e.quantity:,} on hand"
                + (f"\n{e.value:,.0f} at cost" if e.value is not None else "")
                + ("\nClick to open the warehouse" if self.on_click else ""))

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, rh = self.width(), self.row_h()
        for i, e in enumerate(self.rows):
            y = i * rh
            p.setPen(QPen(LINE, 1))
            p.drawLine(QPointF(0, y), QPointF(w, y))
            self.paint_hover(p, i, y)
            p.setFont(font(9.5))
            p.setPen(INK)
            p.drawText(QRectF(6, y, w * 0.42, rh), Qt.AlignLeft | Qt.AlignVCenter,
                       _elide(p, e.product, w * 0.42 - 6))
            p.setFont(font(8.5))
            p.setPen(MUTED)
            p.drawText(QRectF(w * 0.43, y, w * 0.30, rh), Qt.AlignLeft | Qt.AlignVCenter,
                       _elide(p, f"{e.batch_no} · {e.warehouse}", w * 0.30))
            p.setFont(font(9.5))
            p.setPen(INK)
            p.drawText(QRectF(w * 0.70, y, w * 0.13, rh), Qt.AlignRight | Qt.AlignVCenter, f"{e.quantity:,}")
            hot = e.days_left <= 30
            text = "expired" if e.days_left < 0 else f"{e.days_left} d"
            p.setFont(font(8.5, 600))
            tw = p.fontMetrics().horizontalAdvance(text) + 14
            chip = QRectF(w - tw - 4, y + rh / 2 - 10, tw, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(DOWN, 36) if hot else alpha(WARN, 42))
            p.drawRoundedRect(chip, 10, 10)
            p.setPen(DOWN.darker(130) if hot else WARN_INK)
            p.drawText(chip, Qt.AlignCenter, text)


class OwedBar(QWidget):
    """Money owed by age: one segmented bar, then a key with the amount in each bucket."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(74)
        self.setMouseTracking(True)
        self.buckets: list[tuple[str, float]] = []
        self.fmt: Callable[[float], str] = lambda v: f"{v:,.0f}"
        self.on_click: Callable[[], None] | None = None

    def set(self, buckets, fmt, on_click=None) -> None:
        self.buckets = [(n, float(v)) for n, v in buckets]
        self.fmt, self.on_click = fmt, on_click
        self.setCursor(Qt.PointingHandCursor if on_click else Qt.ArrowCursor)
        self.setToolTip("\n".join(f"{n}: {fmt(v)}" for n, v in self.buckets)
                        + ("\nClick to see who owes it" if on_click else ""))
        self.update()

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        total = sum(v for _n, v in self.buckets)
        x = 0.0
        parts = [(i, v) for i, (_n, v) in enumerate(self.buckets) if v > 0]
        gaps = 4 * max(len(parts) - 1, 0)
        p.setPen(Qt.NoPen)
        if total <= 0:
            p.setBrush(SOFT)
            p.drawRoundedRect(QRectF(0, 6, w, 10), 5, 5)
        for i, v in parts:
            seg = max(6.0, v / total * (w - gaps))
            p.setBrush(AGE[i % len(AGE)])
            p.drawRoundedRect(QRectF(x, 6, seg, 10), 5, 5)
            x += seg + 4
        cw = w / max(len(self.buckets), 1)
        for i, (n, v) in enumerate(self.buckets):
            cx = i * cw
            p.setBrush(AGE[i % len(AGE)])
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(cx, 32, 8, 8), 2.5, 2.5)
            p.setFont(font(8.5))
            p.setPen(INK2)
            p.drawText(QRectF(cx + 12, 26, cw - 14, 20), Qt.AlignLeft | Qt.AlignVCenter, _elide(p, n, cw - 14))
            p.setFont(font(10, 600 if v else 400))
            p.setPen(INK if v else MUTED)
            p.drawText(QRectF(cx, 46, cw - 4, 22), Qt.AlignLeft | Qt.AlignVCenter, compact(v) if v else "—")

    def mousePressEvent(self, _e):  # noqa: N802
        if self.on_click:
            self.on_click()


class WarehouseStrip(QWidget):
    """One column per warehouse: name, value, expiring chip, share track."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(56)
        self.setMouseTracking(True)
        self.items: list[tuple[str, float, int, str]] = []   # name, value, expiring, tooltip
        self.on_click: Callable[[int], None] | None = None
        self.hover = -1

    def set(self, items, on_click=None) -> None:
        self.items, self.on_click = list(items), on_click
        self.setCursor(Qt.PointingHandCursor if on_click else Qt.ArrowCursor)
        self.update()

    def _col(self, x: float) -> int:
        n = len(self.items)
        i = int(x // (self.width() / n)) if n else -1
        return i if 0 <= i < n else -1

    def paintEvent(self, _e):  # noqa: N802
        if not self.items:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.items)
        cw = self.width() / n
        total = sum(v for _n, v, _e2, _t in self.items) or 1
        for i, (name, v, exp, _tip) in enumerate(self.items):
            x0, x1 = i * cw + 4, (i + 1) * cw - 18
            if i == self.hover and self.on_click:
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(SOFT, 230))
                p.drawRoundedRect(QRectF(i * cw, 0, cw - 12, self.height()), 8, 8)
            p.setFont(font(10, 600))
            p.setPen(INK)
            val = compact(v)
            vw = p.fontMetrics().horizontalAdvance(val)
            p.drawText(QRectF(x0, 6, x1 - x0, 24), Qt.AlignRight | Qt.AlignVCenter, val)
            right = x1 - vw - 8
            if exp:
                p.setFont(font(8.5, 600))
                t = f"⚠ {exp}"
                tw = p.fontMetrics().horizontalAdvance(t) + 12
                chip = QRectF(right - tw, 8, tw, 20)
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(WARN, 42))
                p.drawRoundedRect(chip, 10, 10)
                p.setPen(WARN_INK)
                p.drawText(chip, Qt.AlignCenter, t)
                right -= tw + 6
            p.setFont(font(10))
            p.setPen(INK)
            p.drawText(QRectF(x0, 6, right - x0, 24), Qt.AlignLeft | Qt.AlignVCenter,
                       _elide(p, name, right - x0))
            track = QRectF(x0, 40, x1 - x0, 3)
            p.setPen(Qt.NoPen)
            p.setBrush(LINE)
            p.drawRoundedRect(track, 1.5, 1.5)
            p.setBrush(alpha(MONEY, 200))
            p.drawRoundedRect(QRectF(x0, 40, max(3.0, (x1 - x0) * v / total), 3), 1.5, 1.5)

    def mouseMoveEvent(self, e):  # noqa: N802
        i = self._col(e.position().x())
        if i != self.hover:
            self.hover = i
            self.update()
        if i >= 0:
            QToolTip.showText(QCursor.pos(), self.items[i][3], self)

    def leaveEvent(self, _e):  # noqa: N802
        self.hover = -1
        self.update()

    def mousePressEvent(self, e):  # noqa: N802
        i = self._col(e.position().x())
        if i >= 0 and self.on_click:
            self.on_click(i)


class TodoTile(QFrame):
    """Small count tile; warm when something is waiting."""

    def __init__(self, label: str, tip: str = ""):
        super().__init__()
        self.setObjectName("Todo")
        self.setToolTip(tip)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        self.label = QLabel(label)
        self.value = QLabel("—")
        lay.addWidget(self.label, 1)
        lay.addWidget(self.value)
        self.set(0)

    def set(self, n: int, hot: bool = False) -> None:
        s = SCALE[0]
        self.value.setText(f"{n:,}")
        bg = "rgba(201,138,0,30)" if hot and n else "#f0f2f1"
        self.setStyleSheet(f"#Todo {{ background:{bg}; border-radius:10px; }}")
        self.label.setStyleSheet(f"color:#46514b; font-size:{9.5 * s:.1f}pt; background:transparent;")
        self.value.setStyleSheet(
            f"font-size:{14 * s:.1f}pt; background:transparent; "
            + ("color:#17201b; font-weight:600;" if n else "color:#66706a;"))
