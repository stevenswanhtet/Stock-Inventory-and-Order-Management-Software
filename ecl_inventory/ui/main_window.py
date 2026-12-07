"""Main window: sidebar navigation filtered by the user's role."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap, QPolygonF, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QStackedWidget, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from ..config import APP_TITLE, APP_VERSION, get_database_url, resource_path
from ..security import Perm
from .login import ChangePasswordDialog, describe_url
from .pages.admin import AuditLogPage, SettingsPage, UsersPage
from .pages.invoices import InvoicesPage
from .pages.masterdata import (CustomersPage, DepartmentsPage, ProductsPage, SuppliersPage,
                               WarehousesPage)
from .pages.purchasing import PurchaseOrdersPage
from .pages.reports import ReportsPage
from .pages.sales import SalesOrdersPage
from .pages.stock import StockPage
from .pages.supplier_returns import SupplierReturnsPage
from .widgets import AppContext, Page, account_button, guide_button, top_button, training_banner

AUTO_REFRESH_MS = 60_000
HEADING = Qt.UserRole + 1          # item data: section name on heading rows


def menu_icon(colour: str = "#33433A") -> QIcon:
    """Three-line 'menu' icon, drawn so it looks the same on every system."""
    pm = QPixmap(36, 36)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(colour))
    for y in (9, 16.5, 24):
        p.drawRoundedRect(6, y, 24, 3, 1.5, 1.5)
    p.end()
    return QIcon(pm)


class _SidebarDelegate(QStyledItemDelegate):
    """Draws section headings as small capitals with an open/closed arrow."""

    def __init__(self, collapsed: set[str], parent=None):
        super().__init__(parent)
        self.collapsed = collapsed

    def sizeHint(self, option, index):  # noqa: N802
        size = super().sizeHint(option, index)
        if index.data(HEADING):
            size.setHeight(size.height() + 8)
        return size

    def paint(self, painter, option, index):
        name = index.data(HEADING)
        if not name:
            return super().paint(painter, option, index)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = option.rect
        hover = bool(option.state & QStyle.State_MouseOver)
        colour = QColor("#D5E5DB" if hover else "#93B8A3")
        f = QFont(option.font)
        f.setPointSizeF(max(8.5, f.pointSizeF() * 0.82))
        f.setBold(True)
        f.setLetterSpacing(QFont.PercentageSpacing, 108)
        painter.setFont(f)
        painter.setPen(colour)
        text_rect = QRect(r.left() + 20, r.top() + 10, r.width() - 50, r.height() - 10)
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, name.upper())
        # arrow at the right: pointing down when open, right when folded
        cx, cy = r.right() - 26, text_rect.center().y() + 1
        if name in self.collapsed:
            pts = [QPointF(cx - 2.5, cy - 4.5), QPointF(cx + 2.5, cy), QPointF(cx - 2.5, cy + 4.5)]
        else:
            pts = [QPointF(cx - 4.5, cy - 2.5), QPointF(cx + 4.5, cy - 2.5), QPointF(cx, cy + 2.5)]
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawPolygon(QPolygonF(pts))
        painter.restore()


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.logout_requested = False
        self.setWindowTitle(APP_TITLE)
        self.resize(1360, 820)
        self.setMinimumSize(1100, 640)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)

        # Sidebar ---------------------------------------------------------------
        self.side = side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(240)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 16, 0, 12)
        brand = QHBoxLayout()
        brand.setContentsMargins(16, 0, 12, 12)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(resource_path("assets", "logo.png"))).scaledToHeight(
            54, Qt.SmoothTransformation))
        logo.setStyleSheet("background: white; border-radius: 6px; padding: 3px;")
        brand.addWidget(logo)
        names = QVBoxLayout()
        t1 = QLabel("Eucalyptus")
        t1.setObjectName("SidebarTitle")
        t2 = QLabel("Inventory & Orders")
        t2.setObjectName("SidebarSub")
        names.addWidget(t1)
        names.addWidget(t2)
        brand.addLayout(names, 1)
        sl.addLayout(brand)
        self.prefs = QSettings("Eucalyptus", "Inventory")
        self.collapsed: set[str] = set(filter(None, str(self.prefs.value("sidebar/collapsed", "")).split("|")))
        self.nav = QListWidget()
        self.nav.setIconSize(QSize(0, 0))
        self.nav.setMouseTracking(True)
        self.nav.setItemDelegate(_SidebarDelegate(self.collapsed, self.nav))
        self.nav.itemClicked.connect(self._heading_clicked)
        sl.addWidget(self.nav, 1)
        ver = QLabel(f"Version {APP_VERSION}")
        ver.setObjectName("SidebarSub")
        ver.setContentsMargins(20, 0, 8, 4)
        sl.addWidget(ver)
        root.addWidget(side)

        # Content ---------------------------------------------------------------
        right = QVBoxLayout()
        right.setSpacing(0)
        self.top = top = QFrame()
        top.setObjectName("TopBar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(10, 10, 18, 10)
        self.menu_btn = top_button("", "Hide or show the menu (Ctrl+M)")
        self.menu_btn.setIcon(menu_icon())
        self.menu_btn.setIconSize(QSize(20, 20))
        self.menu_btn.clicked.connect(lambda: self.set_sidebar(not self.side.isVisible()))
        QShortcut(QKeySequence("Ctrl+M"), self, activated=lambda: self.set_sidebar(not self.side.isVisible()))
        tl.addWidget(self.menu_btn)
        self.page_title = QLabel()
        self.page_title.setObjectName("PageTitle")
        tl.addWidget(self.page_title)
        tl.addStretch(1)
        refresh = top_button("Refresh", "Reload the latest data from the shared database (F5)")
        refresh.setShortcut("F5")
        refresh.clicked.connect(self.refresh_current)
        account = account_button(ctx.user, lambda: ChangePasswordDialog(ctx.user, parent=self).exec(),
                                 self._logout)
        for b in (guide_button(), refresh, account):
            tl.addWidget(b)
        right.addWidget(top)
        if ctx.training:
            right.addWidget(training_banner())
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        holder = QWidget()
        holder.setLayout(right)
        root.addWidget(holder, 1)

        self.statusBar().showMessage(f"Connected to {describe_url(get_database_url())}")

        # Pages filtered by permission ------------------------------------------------
        c = ctx.can
        self.pages: list[Page] = []
        # Charts and figures live in the separate EOS Dashboard app (Managers and Admins).
        self._section("Sales")
        if c(Perm.VIEW_SALES_ORDERS):
            self._add("Customer Orders", SalesOrdersPage(ctx))
        if c(Perm.VIEW_INVOICES):
            self._add("Invoices", InvoicesPage(ctx))
        self._section("Stock")
        if c(Perm.VIEW_STOCK):
            self._add("Stock", StockPage(ctx))
        if c(Perm.VIEW_PURCHASE_ORDERS):
            self._add("Purchase Orders", PurchaseOrdersPage(ctx))
            self._add("Supplier Returns", SupplierReturnsPage(ctx))
        self._section("Records")
        if c(Perm.VIEW_PRODUCTS):
            self._add("Products", ProductsPage(ctx))
        if c(Perm.VIEW_CUSTOMERS):
            self._add("Customers", CustomersPage(ctx))
        if c(Perm.VIEW_SUPPLIERS):
            self._add("Suppliers", SuppliersPage(ctx))
        if c(Perm.EDIT_WAREHOUSES):
            self._add("Warehouses", WarehousesPage(ctx))
        if c(Perm.EDIT_DEPARTMENTS):
            self._add("Departments", DepartmentsPage(ctx))
        self._section("Reports")
        if c(Perm.VIEW_STOCK_REPORTS) or c(Perm.VIEW_SALES_PERFORMANCE):
            self._add("Reports", ReportsPage(ctx))
        self._section("Administration")
        if c(Perm.MANAGE_USERS):
            self._add("Users & Roles", UsersPage(ctx))
        if c(Perm.VIEW_AUDIT_LOG):
            self._add("Audit Log", AuditLogPage(ctx))
        if c(Perm.MANAGE_SETTINGS):
            self._add("Company Settings", SettingsPage(ctx))
        self._section(None)
        for name in self.collapsed:
            self._fold(name, True)
        self.set_sidebar(self.prefs.value("sidebar/visible", "true") not in ("false", False))
        self.nav.currentRowChanged.connect(self._switch)
        self.navigate(self.pages[0].title) if self.pages else None

        ctx.listeners.append(self.refresh_current)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start(AUTO_REFRESH_MS)

    _pending_section: str | None = None

    def _section(self, name: str | None) -> None:
        """Start a group in the menu; its heading is only shown if the group gets a screen."""
        self._pending_section = name

    def _add(self, name: str, page: Page) -> None:
        if self._pending_section:
            head = QListWidgetItem("", self.nav)
            head.setData(HEADING, self._pending_section)
            head.setFlags(Qt.ItemIsEnabled)            # clickable, never selected
            head.setToolTip("Click to fold or unfold this group")
            self._pending_section = None
        page.title = name
        self.pages.append(page)
        self.stack.addWidget(page)
        item = QListWidgetItem(name, self.nav)
        item.setData(Qt.UserRole, len(self.pages) - 1)

    def _heading_clicked(self, item: QListWidgetItem) -> None:
        name = item.data(HEADING)
        if name:
            self._fold(name, name not in self.collapsed)
            self.prefs.setValue("sidebar/collapsed", "|".join(sorted(self.collapsed)))

    def _fold(self, name: str, fold: bool) -> None:
        """Hide or show the screens under one heading."""
        (self.collapsed.add if fold else self.collapsed.discard)(name)
        inside = False
        for row in range(self.nav.count()):
            item = self.nav.item(row)
            if item.data(HEADING):
                inside = item.data(HEADING) == name
            elif inside:
                item.setHidden(fold)
        self.nav.viewport().update()

    def set_sidebar(self, visible: bool) -> None:
        self.side.setVisible(visible)
        self.prefs.setValue("sidebar/visible", "true" if visible else "false")

    def navigate(self, name: str) -> None:
        for row in range(self.nav.count()):
            item = self.nav.item(row)
            idx = item.data(Qt.UserRole)
            if idx is not None and self.pages[idx].title == name:
                if item.isHidden():                    # open its group first
                    head = next(self.nav.item(r) for r in range(row, -1, -1)
                                if self.nav.item(r).data(HEADING))
                    self._fold(head.data(HEADING), False)
                self.nav.setCurrentRow(row)
                return

    def _switch(self, row: int) -> None:
        item = self.nav.item(row) if row >= 0 else None
        idx = item.data(Qt.UserRole) if item else None
        if idx is None:
            return
        self.stack.setCurrentIndex(idx)
        self.page_title.setText(self.pages[idx].title)
        self.refresh_current()

    def refresh_current(self) -> None:
        page = self.stack.currentWidget()
        if isinstance(page, Page):
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                page.refresh()
            finally:
                QApplication.restoreOverrideCursor()

    def _auto_refresh(self) -> None:
        # Keep lists current with other users' changes, but never while a dialog is open
        # or on the settings form (which would discard unsaved edits).
        if QApplication.activeModalWidget() is None and self.isActiveWindow() \
                and not isinstance(self.stack.currentWidget(), SettingsPage):
            self.refresh_current()

    def _logout(self) -> None:
        self.timer.stop()
        self.ctx.listeners.clear()
        self.logout_requested = True
        self.close()
