"""Main window: sidebar navigation filtered by the user's role."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..config import APP_TITLE, get_database_url, resource_path
from ..security import Perm
from .login import ChangePasswordDialog, describe_url
from .pages.admin import AuditLogPage, SettingsPage, UsersPage
from .pages.dashboard import DashboardPage
from .pages.invoices import InvoicesPage
from .pages.masterdata import (CustomersPage, DepartmentsPage, ProductsPage, SuppliersPage,
                               WarehousesPage)
from .pages.purchasing import PurchaseOrdersPage
from .pages.reports import ReportsPage
from .pages.sales import SalesOrdersPage
from .pages.stock import StockPage
from .widgets import AppContext, Page, guide_button, training_banner

AUTO_REFRESH_MS = 60_000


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
        side.setFixedWidth(230)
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
        self.nav = QListWidget()
        self.nav.setIconSize(QSize(0, 0))
        sl.addWidget(self.nav, 1)
        who = QLabel(f"{ctx.user.full_name}\n{ctx.user.role.label}")
        who.setObjectName("SidebarSub")
        who.setContentsMargins(16, 0, 8, 6)
        sl.addWidget(who)
        root.addWidget(side)

        # Content ---------------------------------------------------------------
        right = QVBoxLayout()
        right.setSpacing(0)
        self.top = top = QFrame()
        top.setObjectName("TopBar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(18, 10, 18, 10)
        self.page_title = QLabel()
        self.page_title.setObjectName("PageTitle")
        tl.addWidget(self.page_title)
        tl.addStretch(1)
        refresh = QPushButton("Refresh")
        refresh.setToolTip("Reload the latest data from the shared database (F5)")
        refresh.setShortcut("F5")
        refresh.clicked.connect(self.refresh_current)
        pw = QPushButton("Change password")
        pw.clicked.connect(lambda: ChangePasswordDialog(ctx.user, parent=self).exec())
        logout = QPushButton("Log out")
        logout.clicked.connect(self._logout)
        for b in (guide_button(), refresh, pw, logout):
            tl.addWidget(b)
        right.addWidget(top)
        if ctx.training:
            right.addWidget(training_banner())
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        holder = QWidget()
        holder.setLayout(right)
        root.addWidget(holder, 1)

        self.statusBar().showMessage(f"Connected to {describe_url(get_database_url())}  |  "
                                     f"Signed in as {ctx.user.username} ({ctx.user.role.label})")

        # Pages filtered by permission ------------------------------------------------
        c = ctx.can
        self.pages: list[Page] = []
        self._add("Dashboard", DashboardPage(ctx, self.navigate, self.set_presentation))
        if c(Perm.VIEW_SALES_ORDERS):
            self._add("Customer Orders", SalesOrdersPage(ctx))
        if c(Perm.VIEW_INVOICES):
            self._add("Invoices", InvoicesPage(ctx))
        if c(Perm.VIEW_STOCK):
            self._add("Stock", StockPage(ctx))
        if c(Perm.VIEW_PURCHASE_ORDERS):
            self._add("Purchase Orders", PurchaseOrdersPage(ctx))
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
        if c(Perm.VIEW_STOCK_REPORTS) or c(Perm.VIEW_SALES_PERFORMANCE):
            self._add("Reports", ReportsPage(ctx))
        if c(Perm.MANAGE_USERS):
            self._add("Users & Roles", UsersPage(ctx))
        if c(Perm.VIEW_AUDIT_LOG):
            self._add("Audit Log", AuditLogPage(ctx))
        if c(Perm.MANAGE_SETTINGS):
            self._add("Company Settings", SettingsPage(ctx))
        self.nav.currentRowChanged.connect(self._switch)
        self.nav.setCurrentRow(0)

        ctx.listeners.append(self.refresh_current)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start(AUTO_REFRESH_MS)

    def set_presentation(self, on: bool) -> None:
        """Full-screen dashboard for meetings: hide navigation and chrome."""
        for w in (self.side, self.top, self.statusBar()):
            w.setVisible(not on)
        if on:
            self._was_maximized = self.isMaximized()
            self.showFullScreen()
        elif self.isFullScreen():
            self.showMaximized() if getattr(self, "_was_maximized", False) else self.showNormal()

    def keyPressEvent(self, e):  # noqa: N802
        page = self.stack.currentWidget()
        if e.key() == Qt.Key_Escape and getattr(page, "presenting", False):
            page.toggle_presentation(False)
            return
        super().keyPressEvent(e)

    def _add(self, name: str, page: Page) -> None:
        page.title = name
        self.pages.append(page)
        self.stack.addWidget(page)
        QListWidgetItem(name, self.nav)

    def navigate(self, name: str) -> None:
        for i, p in enumerate(self.pages):
            if p.title == name:
                self.nav.setCurrentRow(i)
                return

    def _switch(self, row: int) -> None:
        if row < 0:
            return
        self.stack.setCurrentIndex(row)
        self.page_title.setText(self.pages[row].title)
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
