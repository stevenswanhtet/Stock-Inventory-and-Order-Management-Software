"""Main window: sidebar navigation filtered by the user's role."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QStackedWidget,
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
from .widgets import AppContext, Page, account_button, guide_button, top_button, training_banner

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
        tl.setContentsMargins(18, 10, 18, 10)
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
            head = QListWidgetItem(self._pending_section.upper(), self.nav)
            head.setFlags(Qt.NoItemFlags)
            self._pending_section = None
        page.title = name
        self.pages.append(page)
        self.stack.addWidget(page)
        item = QListWidgetItem(name, self.nav)
        item.setData(Qt.UserRole, len(self.pages) - 1)

    def navigate(self, name: str) -> None:
        for row in range(self.nav.count()):
            item = self.nav.item(row)
            idx = item.data(Qt.UserRole)
            if idx is not None and self.pages[idx].title == name:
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
