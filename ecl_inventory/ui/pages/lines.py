"""Editable product-line grid shared by purchase and sales order dialogs."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QDoubleSpinBox, QHBoxLayout, QHeaderView,
                               QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..widgets import SearchCombo


@dataclass
class ProductInfo:
    id: int
    label: str
    unit: str
    price: Decimal
    cost: Decimal
    tax: Decimal


@dataclass
class LineSpec:
    """Column definition. kind: product | qty | money | pct | info."""
    title: str
    kind: str
    editable: bool = True
    width: int = 110


class LinesEditor(QWidget):
    changed = Signal()

    def __init__(self, specs: list[LineSpec], products: dict[int, ProductInfo], decimals: int,
                 on_product: Callable[[int, ProductInfo], dict] | None = None,
                 compute: Callable[[dict], dict] | None = None, parent=None):
        """``on_product(row, product)`` returns default cell values for a newly chosen product;
        ``compute(values)`` returns values for read-only/info cells (e.g. line amount)."""
        super().__init__(parent)
        self.specs = specs
        self.products = products
        self.decimals = decimals
        self.on_product = on_product
        self.compute = compute
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(specs))
        self.table.setHorizontalHeaderLabels([s.title for s in specs])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hdr = self.table.horizontalHeader()
        for i, s in enumerate(specs):
            if s.kind == "product":
                hdr.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                self.table.setColumnWidth(i, s.width)
        lay.addWidget(self.table)
        bar = QHBoxLayout()
        self.add_btn = QPushButton("+ Add line")
        self.del_btn = QPushButton("Remove line")
        self.add_btn.clicked.connect(lambda: self.add_row())
        self.del_btn.clicked.connect(self.remove_row)
        bar.addWidget(self.add_btn)
        bar.addWidget(self.del_btn)
        bar.addStretch(1)
        self.total_label = QLabel()
        self.total_label.setTextFormat(Qt.RichText)
        bar.addWidget(self.total_label)
        lay.addLayout(bar)

    # -- rows ------------------------------------------------------------------
    def add_row(self, values: dict | None = None) -> int:
        values = values or {}
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, spec in enumerate(self.specs):
            key = spec.title
            if spec.kind == "product":
                w = SearchCombo([(p.label, p.id) for p in self.products.values()],
                                "Type to search products...")
                if values.get(key) is not None:
                    w.set_value(values[key])
                w.currentIndexChanged.connect(lambda _i, combo=w: self._product_changed(combo))
                self.table.setCellWidget(r, c, w)
            elif spec.kind == "qty":
                w = QSpinBox()
                w.setRange(0, 10_000_000)
                w.setGroupSeparatorShown(True)
                w.setValue(int(values.get(key, 1) or 0))
                w.setEnabled(spec.editable)
                w.valueChanged.connect(lambda _v, sp=w: self._recalc_widget(sp))
                self.table.setCellWidget(r, c, w)
            elif spec.kind in ("money", "pct"):
                w = QDoubleSpinBox()
                w.setDecimals(self.decimals if spec.kind == "money" else 2)
                w.setRange(0, 1e12 if spec.kind == "money" else 100)
                w.setGroupSeparatorShown(True)
                w.setValue(float(values.get(key, 0) or 0))
                w.setEnabled(spec.editable)
                w.setButtonSymbols(QDoubleSpinBox.NoButtons)
                w.valueChanged.connect(lambda _v, sp=w: self._recalc_widget(sp))
                self.table.setCellWidget(r, c, w)
            else:
                item = QTableWidgetItem(str(values.get(key, "")))
                item.setFlags(Qt.ItemIsEnabled)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(r, c, item)
        self._recalc(r)
        return r

    def remove_row(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        if not rows and self.table.rowCount():
            rows = [self.table.currentRow()] if self.table.currentRow() >= 0 else []
        for r in rows:
            self.table.removeRow(r)
        self._update_total()

    def _row_of(self, widget: QWidget) -> int:
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                if self.table.cellWidget(r, c) is widget:
                    return r
        return -1

    def _product_changed(self, combo: SearchCombo) -> None:
        r = self._row_of(combo)
        pid = combo.value()
        if r < 0 or pid is None:
            return
        if self.on_product:
            defaults = self.on_product(r, self.products[pid])
            for c, spec in enumerate(self.specs):
                if spec.title in defaults:
                    self._set_cell(r, c, defaults[spec.title])
        self._recalc(r)

    def _recalc_widget(self, w: QWidget) -> None:
        r = self._row_of(w)
        if r >= 0:
            self._recalc(r)

    def _set_cell(self, r: int, c: int, value) -> None:
        w = self.table.cellWidget(r, c)
        if isinstance(w, QSpinBox):
            w.blockSignals(True)
            w.setValue(int(value or 0))
            w.blockSignals(False)
        elif isinstance(w, QDoubleSpinBox):
            w.blockSignals(True)
            w.setValue(float(value or 0))
            w.blockSignals(False)
        elif w is None:
            item = self.table.item(r, c)
            if item:
                item.setText(str(value))

    def row_values(self, r: int) -> dict:
        out = {}
        for c, spec in enumerate(self.specs):
            w = self.table.cellWidget(r, c)
            if isinstance(w, SearchCombo):
                out[spec.title] = w.value()
            elif isinstance(w, QSpinBox):
                out[spec.title] = w.value()
            elif isinstance(w, QDoubleSpinBox):
                out[spec.title] = Decimal(str(round(w.value(), w.decimals())))
            else:
                item = self.table.item(r, c)
                out[spec.title] = item.text() if item else ""
        return out

    def all_values(self) -> list[dict]:
        return [self.row_values(r) for r in range(self.table.rowCount())]

    def _recalc(self, r: int) -> None:
        if self.compute:
            vals = self.compute(self.row_values(r))
            for c, spec in enumerate(self.specs):
                if spec.title in vals and spec.kind == "info":
                    self._set_cell(r, c, vals[spec.title])
        self._update_total()

    def recalc_all(self) -> None:
        for r in range(self.table.rowCount()):
            self._recalc(r)

    def _update_total(self) -> None:
        self.changed.emit()
