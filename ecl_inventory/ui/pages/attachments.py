"""Files kept with a customer order: PDF, pictures, Word and Excel, up to 10 MB each.

The files are stored in the database, so every PC sees the same files. On a new order the
files wait in the form and are saved together with the order; on an existing order a file is
saved (or removed) at once."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...security import Perm
from ...services import sales
from ..widgets import confirm, fmt_date, run_service


def _size(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


def open_bytes(name: str, data: bytes) -> None:
    """Write a file to a temporary folder and open it with the PC's usual program."""
    out = Path(tempfile.gettempdir()) / "EucalyptusAttachments"
    out.mkdir(exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]+', "_", name) or "file"
    path = out / safe
    path.write_bytes(data)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


# Switched off in 0.2 to save database storage. The code stays so it can be switched back on;
# files already attached stay in the database, unseen.
ATTACHMENTS_ENABLED = False


class AttachmentsPanel(QWidget):
    """List of an order's files with Add / Open / Remove buttons."""

    def __init__(self, ctx, order_id: int | None = None, editable: bool = True, parent=None):
        super().__init__(parent)
        self.ctx, self.order_id = ctx, order_id
        self.editable = editable and ctx.can(Perm.CREATE_SALES_ORDERS)
        self.pending: list[tuple[str, bytes]] = []          # new order: saved with the order
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.list = QListWidget()
        self.list.setMinimumHeight(60)
        self.list.setMaximumHeight(120)
        self.list.itemDoubleClicked.connect(lambda _i: self._open())
        self.list.itemSelectionChanged.connect(self._buttons)
        self.empty = QLabel("No files attached")
        self.empty.setObjectName("Hint")
        bar = QHBoxLayout()
        self.add_btn = QPushButton("Attach file...")
        self.add_btn.setToolTip("PDF, pictures, Word or Excel, up to 10 MB each")
        self.open_btn = QPushButton("Open")
        self.remove_btn = QPushButton("Remove")
        self.add_btn.clicked.connect(self._add)
        self.open_btn.clicked.connect(self._open)
        self.remove_btn.clicked.connect(self._remove)
        self.add_btn.setVisible(self.editable)
        self.remove_btn.setVisible(self.editable)
        bar.addWidget(self.add_btn)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.remove_btn)
        bar.addStretch(1)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.empty)
        lay.addLayout(bar)
        self.reload()

    # ---- list -----------------------------------------------------------------------------
    def reload(self):
        self.list.clear()
        if self.order_id:
            def load(s):
                o = sales.get_order(s, self.ctx.user, self.order_id)
                return [(a.id, a.filename, a.size,
                         f"{a.uploaded_by.full_name if a.uploaded_by else ''}, {fmt_date(a.uploaded_at)}")
                        for a in sorted(o.attachments, key=lambda a: a.id)]
            rows = run_service(self, load) or []
            for aid, name, size, who in rows:
                it = QListWidgetItem(f"{name}   ({_size(size)})")
                it.setToolTip(f"Added by {who}")
                it.setData(256, aid)
                self.list.addItem(it)
        for i, (name, data) in enumerate(self.pending):
            it = QListWidgetItem(f"{name}   ({_size(len(data))}, saved with the order)")
            it.setData(256, -1 - i)
            self.list.addItem(it)
        self.empty.setVisible(self.list.count() == 0)
        self._buttons()

    def _buttons(self):
        sel = self.list.currentItem() is not None and bool(self.list.selectedItems())
        self.open_btn.setEnabled(sel)
        self.remove_btn.setEnabled(sel)

    def count(self) -> int:
        return self.list.count()

    # ---- actions ----------------------------------------------------------------------------
    def _add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach files", "", sales.attachment_filter())
        for path in paths:
            name = os.path.basename(path)
            try:
                size = os.path.getsize(path)
            except OSError as exc:
                QMessageBox.warning(self, "Cannot read file", f"{name}: {exc}")
                continue
            if size > sales.MAX_ATTACHMENT_BYTES:
                QMessageBox.warning(self, "File too large",
                                    f"{name} is {_size(size)}. Files can be up to 10 MB.\n\n"
                                    "Tip: scan at a lower resolution or save the PDF smaller.")
                continue
            if os.path.splitext(name)[1].lower() not in sales.ATTACHMENT_TYPES:
                QMessageBox.warning(self, "File type not allowed",
                                    f"{name}: only PDF, pictures, Word and Excel files can be attached.")
                continue
            data = Path(path).read_bytes()
            if self.order_id:
                if run_service(self, lambda s, n=name, d=data: sales.add_attachment(
                        s, self.ctx.user, self.order_id, n, d).id) is None:
                    break
            else:
                self.pending.append((name, data))
        self.reload()

    def _selected(self):
        it = self.list.currentItem()
        return it.data(256) if it else None

    def _open(self):
        key = self._selected()
        if key is None:
            return
        if key < 0:
            open_bytes(*self.pending[-1 - key])
            return
        res = run_service(self, lambda s: sales.get_attachment(s, self.ctx.user, key))
        if res:
            open_bytes(*res)

    def _remove(self):
        key = self._selected()
        if key is None:
            return
        if key < 0:
            del self.pending[-1 - key]
            self.reload()
            return
        name = self.list.currentItem().text().split("   (")[0]
        if not confirm(self, "Remove file", f"Remove {name} from this order? This cannot be undone."):
            return
        if run_service(self, lambda s: sales.remove_attachment(s, self.ctx.user, key)):
            self.reload()

    def save_pending(self, order_id: int) -> None:
        """After a new order is saved: store the files chosen while it was being written."""
        self.order_id = order_id
        files, self.pending = self.pending, []
        for name, data in files:
            run_service(self, lambda s, n=name, d=data: sales.add_attachment(
                s, self.ctx.user, order_id, n, d).id)

