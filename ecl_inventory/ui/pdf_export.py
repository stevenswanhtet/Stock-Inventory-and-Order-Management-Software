"""Save what is on screen in the dashboard app as a landscape A4 PDF handout."""
from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRect, Qt
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QFrame, QPushButton, QWidget


def render_widget_pdf(content: QWidget, path: str, header: str) -> None:
    """Landscape A4 PDF of ``content``, split across pages only where a card starts."""
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape,
                                     QMarginsF(10, 10, 10, 10), QPageLayout.Millimeter))
    writer.setResolution(150)
    writer.setTitle(header)
    # On-screen-only buttons (Table, Export CSV) are hidden for the snapshot.
    buttons = [b for b in content.findChildren(QPushButton) if b.isVisible() and b.property("screen_only")]
    for b in buttons:
        b.setVisible(False)
    pix = content.grab()
    for b in buttons:
        b.setVisible(True)
    boxes = [w for w in content.findChildren(QFrame) if w.objectName() == "Card" and w.isVisible()]
    tops = sorted({w.mapTo(content, w.rect().topLeft()).y() - 6 for w in boxes})
    painter = QPainter(writer)
    page = writer.pageLayout().paintRectPixels(writer.resolution())
    page = QRect(0, 0, page.width(), page.height())
    header_h = 60
    f = QFont()
    f.setPointSize(12)
    f.setBold(True)
    scale = min(page.width() / max(pix.width(), 1), 1.6)
    slice_h = int((page.height() - header_h) / scale)
    y = 0
    first = True
    while y < pix.height():
        if not first:
            writer.newPage()
        painter.setFont(f)
        painter.drawText(QRect(0, 0, page.width(), header_h), Qt.AlignLeft | Qt.AlignVCenter, header)
        end = y + slice_h
        if end < pix.height():
            fits = [t for t in tops if y < t <= end]
            end = max(fits) if fits else end
        end = min(end, pix.height())
        part = pix.copy(0, y, pix.width(), end - y)
        painter.drawPixmap(QRect(0, header_h, int(part.width() * scale), int(part.height() * scale)), part)
        y = end
        first = False
    painter.end()
