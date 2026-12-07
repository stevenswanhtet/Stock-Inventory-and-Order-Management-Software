"""Reusable widgets and helpers for the desktop UI."""
from __future__ import annotations

import csv
import datetime as dt
import traceback
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Iterable

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDateEdit,
                               QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import db
from ..clock import today as _today
from ..security import CurrentUser, Perm
from ..services.common import ServiceError
from .style import DANGER_BG, STATUS_COLOURS, WARN_BG


# ---------------------------------------------------------------------------
# Application context
# ---------------------------------------------------------------------------

@dataclass
class AppContext:
    user: CurrentUser
    company_name: str = "Eucalyptus Co.Ltd"
    currency: str = "MMK"
    decimals: int = 0
    expiry_warning_days: int = 90
    training: bool = False
    listeners: list[Callable[[], None]] = field(default_factory=list)

    def can(self, perm: Perm) -> bool:
        return self.user.can(perm)

    def reload_settings(self) -> None:
        from ..services.common import get_settings
        with db.session_scope() as s:
            st = get_settings(s)
            self.company_name = st.company_name
            self.currency = st.currency_code
            self.decimals = st.currency_decimals
            self.expiry_warning_days = st.expiry_warning_days
            self.training = bool(st.training_mode)

    def money(self, value: Decimal | int | float | None) -> str:
        if value is None:
            return ""
        return f"{Decimal(value):,.{self.decimals}f}"

    def data_changed(self) -> None:
        """Ask every page to refresh after a change."""
        for fn in list(self.listeners):
            fn()


def guide_button() -> QPushButton:
    """Top-bar button that opens the PDF user guide."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    from ..config import user_guide_path
    b = QPushButton("Help")
    b.setObjectName("TopButton")
    b.setToolTip("Open the user guide: step-by-step instructions for every screen (F1)")
    b.setShortcut("F1")
    b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(user_guide_path()))))
    return b


def top_button(text: str, tip: str = "") -> QPushButton:
    """Quiet, borderless button for the top bar."""
    b = QPushButton(text)
    b.setObjectName("TopButton")
    b.setToolTip(tip)
    return b


def account_button(user: CurrentUser, on_password: Callable[[], None],
                   on_logout: Callable[[], None], logout_text: str = "Log out") -> QWidget:
    """Top-bar menu with the signed-in person: change password and log out."""
    from PySide6.QtWidgets import QMenu, QToolButton
    b = QToolButton()
    b.setObjectName("TopButton")
    b.setText(user.full_name)
    b.setToolTip(f"Signed in as {user.username} ({user.role.label})")
    b.setPopupMode(QToolButton.InstantPopup)
    menu = QMenu(b)
    head = menu.addAction(f"{user.full_name} · {user.role.label}")
    head.setEnabled(False)
    menu.addSeparator()
    menu.addAction("Change password…", on_password)
    menu.addAction(logout_text, on_logout)
    b.setMenu(menu)
    return b


def training_banner() -> QLabel:
    """Amber strip shown on every screen when connected to the trial (sample data) database."""
    lab = QLabel("<b>Trial database</b> &nbsp;·&nbsp; sample records for trying out the software, "
                 "not real business data")
    lab.setAlignment(Qt.AlignCenter)
    lab.setStyleSheet("background:#FFF4D6; color:#7A4B00; padding:4px; font-size:10pt;"
                      "border-bottom:1px solid #F3DFA8;")
    return lab


def fmt_date(d: dt.date | dt.datetime | None) -> str:
    if d is None:
        return ""
    if isinstance(d, dt.datetime):
        from ..clock import to_local
        return to_local(d).strftime("%d %b %Y %H:%M")      # stored in UTC, shown in local time
    return d.strftime("%d %b %Y")


def fmt_rate(v: Decimal) -> str:
    s = f"{Decimal(v):f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


# ---------------------------------------------------------------------------
# Running service calls safely
# ---------------------------------------------------------------------------

def run_service(parent: QWidget | None, fn: Callable, *args, success: str | None = None, **kwargs):
    """Run ``fn(session, *args, **kwargs)`` in a transaction; show errors nicely.

    Returns the function result, or ``None`` if it failed.
    """
    try:
        with db.session_scope() as s:
            result = fn(s, *args, **kwargs)
    except ServiceError as exc:
        QMessageBox.warning(parent, "Cannot complete", str(exc))
        return None
    except Exception as exc:  # noqa: BLE001
        show_error(parent, "Something went wrong", exc)
        return None
    if success:
        QMessageBox.information(parent, "Done", success)
    return result


def show_error(parent: QWidget | None, title: str, exc: BaseException) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Critical)
    box.setWindowTitle(title)
    msg = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
    box.setText(f"{msg[:300]}\n\nIf this keeps happening, check the database connection or "
                "contact your administrator.")
    box.setDetailedText("".join(traceback.format_exception(exc)))
    box.exec()


def confirm(parent: QWidget, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes


def primary_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("Primary")
    return b


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

class _Item(QTableWidgetItem):
    """Table item that sorts by a typed key instead of display text."""

    def __init__(self, text: str, sort_key: Any = None):
        super().__init__(text)
        self._key = sort_key if sort_key is not None else text.lower()

    def __lt__(self, other: QTableWidgetItem) -> bool:
        ok = getattr(other, "_key", None)
        try:
            return self._key < ok
        except TypeError:
            return str(self._key) < str(ok)


@dataclass
class Column:
    title: str
    align_right: bool = False
    width: int | None = None
    stretch: bool = False


class DataTable(QTableWidget):
    """Read-only, sortable table. Each row carries an id retrievable via ``selected_id``."""

    activated_id = Signal(object)

    def __init__(self, columns: list[Column], parent: QWidget | None = None):
        super().__init__(0, len(columns), parent)
        self.columns = columns
        self.setHorizontalHeaderLabels([c.title for c in columns])
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(35)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSortingEnabled(True)
        hdr = self.horizontalHeader()
        hdr.setSortIndicator(-1, Qt.AscendingOrder)  # keep the service's ordering until clicked
        hdr.setSortIndicatorShown(True)
        hdr.setToolTip("Click a heading to sort by it; click again to reverse")
        hdr.setHighlightSections(False)
        for i, c in enumerate(columns):
            if c.stretch:
                # Fills the spare width, but never shrinks below a readable size (see _fit).
                hdr.setSectionResizeMode(i, QHeaderView.Interactive)
                self.setColumnWidth(i, 220)
            elif c.width:
                self.setColumnWidth(i, c.width)
            else:
                hdr.setSectionResizeMode(i, QHeaderView.ResizeToContents)
            self.horizontalHeaderItem(i).setTextAlignment(
                (Qt.AlignRight if c.align_right else Qt.AlignLeft) | Qt.AlignVCenter)
        self.doubleClicked.connect(lambda _i: self.activated_id.emit(self.selected_id()))

    def set_rows(self, rows: Iterable[tuple[Any, list[Any]]],
                 row_colour: Callable[[Any], str | None] | None = None,
                 status_col: int | None = None) -> None:
        """rows: iterable of (row_id, [cell values]). Cells may be (text, sort_key) tuples."""
        keep = self.selected_id()
        self.setSortingEnabled(False)
        self.setRowCount(0)
        for r, (row_id, cells) in enumerate(rows):
            self.insertRow(r)
            colour = row_colour(row_id) if row_colour else None
            for c, value in enumerate(cells):
                if isinstance(value, tuple):
                    text, key = value
                elif isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                    text, key = str(value), value
                elif isinstance(value, (dt.date, dt.datetime)):
                    text, key = fmt_date(value), value.isoformat()
                else:
                    text, key = ("" if value is None else str(value)), None
                item = _Item(text, key)
                if c == 0:
                    item.setData(Qt.UserRole, row_id)
                if self.columns[c].align_right:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if colour:
                    item.setBackground(QBrush(QColor(colour)))
                if status_col is not None and c == status_col and text in STATUS_COLOURS:
                    item.setForeground(QBrush(QColor(STATUS_COLOURS[text])))
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                self.setItem(r, c, item)
        self.setSortingEnabled(True)
        if status_col is not None:
            # Status is what people scan for: show it right after the document number.
            hdr = self.horizontalHeader()
            if hdr.visualIndex(status_col) != 1:
                hdr.moveSection(hdr.visualIndex(status_col), 1)
        if keep is not None:
            self.select_id(keep)
        self._fit()

    def _fit(self) -> None:
        """Give stretch columns the spare width, keeping them at least 180 px wide."""
        stretch = [i for i, c in enumerate(self.columns) if c.stretch]
        if not stretch:
            return
        used = sum(self.columnWidth(i) for i in range(self.columnCount()) if i not in stretch)
        spare = self.viewport().width() - used - 2
        each = max(180, spare // len(stretch))
        for i in stretch:
            if self.columnWidth(i) != each:
                self.setColumnWidth(i, each)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def selected_id(self):
        rows = self.selectionModel().selectedRows() if self.selectionModel() else []
        if not rows:
            return None
        item = self.item(rows[0].row(), 0)
        return item.data(Qt.UserRole) if item else None

    def select_id(self, row_id) -> None:
        for r in range(self.rowCount()):
            item = self.item(r, 0)
            if item and item.data(Qt.UserRole) == row_id:
                self.selectRow(r)
                return

    def export_csv(self, parent: QWidget, default_name: str) -> None:
        path, _ = QFileDialog.getSaveFileName(parent, "Export to CSV", default_name, "CSV files (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow([c.title for c in self.columns])
            for r in range(self.rowCount()):
                w.writerow([(self.item(r, c).text() if self.item(r, c) else "")
                            for c in range(self.columnCount())])


def expiry_colour(expiry: dt.date, warning_days: int) -> str | None:
    days = (expiry - _today()).days
    if days <= 0:
        return DANGER_BG
    if days <= warning_days:
        return WARN_BG
    return None


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def date_edit(value: dt.date | None = None, allow_blank: bool = False) -> QDateEdit:
    w = QDateEdit()
    w.setCalendarPopup(True)
    w.setDisplayFormat("dd MMM yyyy")
    if allow_blank:
        w.setSpecialValueText(" ")
        w.setMinimumDate(QDate(2000, 1, 1))
        w.setDate(QDate(2000, 1, 1) if value is None else QDate(value.year, value.month, value.day))
    else:
        v = value or _today()
        w.setDate(QDate(v.year, v.month, v.day))
    return w


def date_value(w: QDateEdit, allow_blank: bool = False) -> dt.date | None:
    if allow_blank and w.date() == w.minimumDate():
        return None
    q = w.date()
    return dt.date(q.year(), q.month(), q.day())


class SearchCombo(QComboBox):
    """Editable combo with type-to-search (matches anywhere in the text)."""

    def __init__(self, items: list[tuple[str, Any]] | None = None, placeholder: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        comp = self.completer()
        comp.setFilterMode(Qt.MatchContains)
        comp.setCompletionMode(QCompleter.PopupCompletion)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        if placeholder:
            self.lineEdit().setPlaceholderText(placeholder)
        if items:
            self.set_items(items)

    def set_items(self, items: list[tuple[str, Any]]) -> None:
        self.blockSignals(True)
        self.clear()
        for text, data in items:
            self.addItem(text, data)
        self.setCurrentIndex(-1)
        self.blockSignals(False)

    def value(self):
        idx = self.findText(self.currentText(), Qt.MatchFixedString)
        return self.itemData(idx) if idx >= 0 else None

    def set_value(self, data) -> None:
        idx = self.findData(data)
        self.setCurrentIndex(idx)


# ---------------------------------------------------------------------------
# Generic form dialog
# ---------------------------------------------------------------------------

@dataclass
class Field:
    key: str
    label: str
    kind: str = "text"          # text | multiline | int | decimal | bool | combo | password
    required: bool = False
    options: list[tuple[str, Any]] | None = None
    readonly: bool = False
    hint: str = ""
    maximum: float = 1e12
    decimals: int = 2


class FormDialog(QDialog):
    """Builds a simple form from a list of ``Field`` definitions."""

    def __init__(self, parent: QWidget, title: str, fields: list[Field], values: dict | None = None,
                 on_submit: Callable[[dict], bool] | None = None, columns: int = 1):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460 if columns == 1 else 820)
        self.fields = fields
        self.on_submit = on_submit
        self.widgets: dict[str, QWidget] = {}
        values = values or {}

        outer = QVBoxLayout(self)
        grid = QHBoxLayout()
        forms = [QFormLayout() for _ in range(columns)]
        for f in forms:
            f.setLabelAlignment(Qt.AlignRight)
            grid.addLayout(f, 1)
        outer.addLayout(grid)
        per_col = -(-len(fields) // columns)
        for i, fdef in enumerate(fields):
            w = self._make(fdef, values.get(fdef.key))
            self.widgets[fdef.key] = w
            label = fdef.label + (" *" if fdef.required else "")
            if fdef.hint:
                box = QVBoxLayout()
                box.setSpacing(1)
                box.addWidget(w)
                h = QLabel(fdef.hint)
                h.setObjectName("Hint")
                h.setWordWrap(True)
                box.addWidget(h)
                holder = QWidget()
                holder.setLayout(box)
                box.setContentsMargins(0, 0, 0, 0)
                forms[i // per_col].addRow(label, holder)
            else:
                forms[i // per_col].addRow(label, w)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setObjectName("Primary")
        buttons.accepted.connect(self._submit)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def _make(self, f: Field, value) -> QWidget:
        if f.kind == "multiline":
            w = QPlainTextEdit(str(value or ""))
            w.setFixedHeight(70)
        elif f.kind == "int":
            w = QSpinBox()
            w.setRange(0, int(min(f.maximum, 2_000_000_000)))
            w.setValue(int(value or 0))
        elif f.kind == "decimal":
            w = QDoubleSpinBox()
            w.setDecimals(f.decimals)
            w.setRange(0, f.maximum)
            w.setGroupSeparatorShown(True)
            w.setValue(float(value or 0))
        elif f.kind == "bool":
            w = QCheckBox()
            w.setChecked(True if value is None else bool(value))
        elif f.kind == "combo":
            w = QComboBox()
            for text, data in f.options or []:
                w.addItem(text, data)
            if value is not None:
                idx = w.findData(value)
                if idx >= 0:
                    w.setCurrentIndex(idx)
        else:
            w = QLineEdit("" if value is None else str(value))
            if f.kind == "password":
                w.setEchoMode(QLineEdit.Password)
        w.setEnabled(not f.readonly)
        return w

    def values(self) -> dict:
        out = {}
        for f in self.fields:
            w = self.widgets[f.key]
            if isinstance(w, QPlainTextEdit):
                out[f.key] = w.toPlainText()
            elif isinstance(w, QSpinBox):
                out[f.key] = w.value()
            elif isinstance(w, QDoubleSpinBox):
                out[f.key] = Decimal(str(round(w.value(), f.decimals)))
            elif isinstance(w, QCheckBox):
                out[f.key] = w.isChecked()
            elif isinstance(w, QComboBox):
                out[f.key] = w.currentData()
            else:
                out[f.key] = w.text()
        return out

    def _submit(self) -> None:
        vals = self.values()
        for f in self.fields:
            if f.required and f.kind in ("text", "multiline", "password") and not str(vals[f.key]).strip():
                QMessageBox.warning(self, "Missing information", f"{f.label} is required.")
                self.widgets[f.key].setFocus()
                return
        if self.on_submit is None or self.on_submit(vals):
            self.accept()


# ---------------------------------------------------------------------------
# Page base class
# ---------------------------------------------------------------------------

class Page(QWidget):
    title = ""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(18, 14, 18, 14)
        self.layout_.setSpacing(10)

    def refresh(self) -> None:  # pragma: no cover - overridden
        pass

    def toolbar(self, *widgets: QWidget, stretch_at: int | None = None) -> QHBoxLayout:
        bar = QHBoxLayout()
        for i, w in enumerate(widgets):
            if stretch_at is not None and i == stretch_at:
                bar.addStretch(1)
            bar.addWidget(w)
        if stretch_at is None or stretch_at >= len(widgets):
            bar.addStretch(1)
        self.layout_.addLayout(bar)
        return bar

    def limit_label(self) -> QLabel:
        """A quiet line under a list, shown only when the list was cut at the newest records."""
        lab = QLabel()
        lab.setObjectName("Hint")
        lab.setVisible(False)
        self.layout_.addWidget(lab)
        return lab

    @staticmethod
    def show_limit(label: QLabel, shown: int, limit: int) -> None:
        label.setVisible(shown >= limit)
        label.setText(f"Showing the newest {limit:,}. Use search or the filters to find older records.")

    def search_box(self, placeholder: str = "Search...") -> QLineEdit:
        box = QLineEdit()
        box.setPlaceholderText(placeholder)
        box.setClearButtonEnabled(True)
        box.setMinimumWidth(260)
        # Wait until typing pauses, so a cloud database is not asked once per key press.
        timer = QTimer(box)
        timer.setSingleShot(True)
        timer.setInterval(350)
        timer.timeout.connect(self.refresh)
        box.textChanged.connect(lambda _t: timer.start())
        return box

    def sort_box(self, table: "DataTable", options: list[tuple[str, int, bool]],
                 key: str | None = None) -> QComboBox:
        """A 'Sort by' menu for ``table``: (label, column, descending). The choice is kept
        between sessions; clicking a column heading also sorts (shown as 'Column heading')."""
        from PySide6.QtCore import QSettings
        combo = QComboBox()
        combo.setToolTip("Sort the list. You can also click any column heading; click it again "
                         "to reverse the order.")
        for label, col, desc in options:
            combo.addItem(f"Sort: {label}", (col, desc))
        combo.addItem("Sort: column heading", None)
        prefs = QSettings("Eucalyptus", "Inventory")
        key = f"sort/{key or type(self).__name__}"
        busy = [False]

        def apply(_i=None):
            data = combo.currentData()
            if data is None:
                return
            busy[0] = True
            table.sortByColumn(data[0], Qt.DescendingOrder if data[1] else Qt.AscendingOrder)
            busy[0] = False
            prefs.setValue(key, combo.currentIndex())

        def header_clicked(col, order):
            if busy[0]:
                return
            for i in range(combo.count() - 1):
                c, d = combo.itemData(i)
                if c == col and d == (order == Qt.DescendingOrder):
                    combo.blockSignals(True)
                    combo.setCurrentIndex(i)
                    combo.blockSignals(False)
                    prefs.setValue(key, i)
                    return
            combo.blockSignals(True)
            combo.setCurrentIndex(combo.count() - 1)
            combo.blockSignals(False)
        combo.currentIndexChanged.connect(apply)
        table.horizontalHeader().sortIndicatorChanged.connect(header_clicked)
        saved = int(prefs.value(key, 0) or 0)
        combo.setCurrentIndex(saved if 0 <= saved < combo.count() - 1 else 0)
        table.sort_default = apply
        apply()
        return combo
