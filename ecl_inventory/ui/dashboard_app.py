"""EOS Dashboard: a separate, read-only app for Managers and Admins.

It signs in against the same live database as the Inventory app, then reconnects with
writes refused, so nothing in this app can change business records.

Tabs: Overview (meeting dashboard) and drill-downs per salesperson, product, customer,
department and warehouse. Clicking a bar, figure or row opens the details behind it;
Back (Alt+Left) returns to the previous view.
"""
from __future__ import annotations

import datetime as dt
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from .. import db
from ..clock import today as _today
from ..config import APP_VERSION, get_database_url, resource_path
from ..security import Perm
from ..services import analytics
from ..services.sales import list_departments, list_salespeople
from .explorer import ExplorerTab, WarehouseTab
from .login import ChangePasswordDialog, LoginDialog, describe_url
from .pages.dashboard import DashboardPage
from .pdf_export import render_widget_pdf
from .style import QSS
from .widgets import (AppContext, account_button, date_edit, date_value, guide_button, run_service,
                      top_button, training_banner)

REFRESH_MS = 5 * 60 * 1000          # meeting screens: fresh figures every 5 minutes


class DashboardWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.logout_requested = False
        self.presenting = False
        self.history: list[tuple[int, object]] = []
        self.setWindowTitle(f"EOS Dashboard – {ctx.company_name}")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 680)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.setCentralWidget(central)

        # Top bar ---------------------------------------------------------------------------
        self.top = QFrame()
        self.top.setObjectName("TopBar")
        tl = QHBoxLayout(self.top)
        tl.setContentsMargins(18, 10, 18, 10)
        title = QLabel(f"EOS Dashboard <span style='color:#5F6B66; font-weight:400; font-size:10pt'>"
                       f"&nbsp; {ctx.company_name} · read-only</span>")
        title.setObjectName("PageTitle")
        tl.addWidget(title)
        tl.addStretch(1)
        self.updated = QLabel()
        self.updated.setObjectName("Hint")
        tl.addWidget(self.updated)
        refresh = top_button("Refresh", "Reload the latest figures (F5). Also refreshes every 5 minutes.")
        refresh.setShortcut("F5")
        refresh.clicked.connect(self.refresh)
        for b in (guide_button(), refresh, account_button(ctx.user, self._password, self._logout, "Sign out")):
            tl.addWidget(b)
        lay.addWidget(self.top)
        self.banner = training_banner() if ctx.training else None
        if self.banner:
            lay.addWidget(self.banner)

        # Filter bar: applies to every tab ----------------------------------------------------
        self.filter_bar = QFrame()
        self.filter_bar.setObjectName("FilterBar")
        self.filter_bar.setStyleSheet("#FilterBar { background: white; }")
        fl = QHBoxLayout(self.filter_bar)
        fl.setContentsMargins(18, 8, 18, 0)
        self.back_btn = QPushButton("◀ Back")
        self.back_btn.setToolTip("Return to the previous view (Alt+Left)")
        self.back_btn.clicked.connect(self.back)
        self.back_btn.setEnabled(False)
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.back)
        fl.addWidget(self.back_btn)
        fl.addSpacing(8)
        self.period = QComboBox()
        for key, label in analytics.PERIODS:
            self.period.addItem(label, key)
        self.period.addItem("Custom dates…", "custom")
        self.period.setCurrentIndex(self.period.findData("this_month"))
        today = _today()
        self.date_from = date_edit(today.replace(day=1))
        self.date_to = date_edit(today)
        self.dept = QComboBox()
        self.salesperson = QComboBox()
        self.period_label = QLabel("Period")
        fl.addWidget(self.period_label)
        fl.addWidget(self.period)
        self.from_label, self.to_label = QLabel("from"), QLabel("to")
        for w in (self.from_label, self.date_from, self.to_label, self.date_to):
            fl.addWidget(w)
            w.setVisible(False)
        self.show_sales = ctx.can(Perm.VIEW_SALES_PERFORMANCE)
        self.show_all = ctx.can(Perm.VIEW_ALL_SALES)
        if self.show_sales:
            fl.addSpacing(8)
            fl.addWidget(QLabel("Department"))
            fl.addWidget(self.dept)
        if self.show_all:
            fl.addWidget(QLabel("Salesperson"))
            fl.addWidget(self.salesperson)
        fl.addStretch(1)
        self.present_btn = QPushButton("Presentation mode")
        self.present_btn.setToolTip("Full screen for meetings (Esc to exit)")
        self.present_btn.clicked.connect(lambda: self.set_presentation(not self.presenting))
        self.pdf_btn = QPushButton("Export PDF")
        self.pdf_btn.setToolTip("Save what is on screen as a PDF handout")
        self.pdf_btn.clicked.connect(self.export_pdf)
        fl.addWidget(self.present_btn)
        fl.addWidget(self.pdf_btn)
        lay.addWidget(self.filter_bar)
        if not self.show_sales:
            self.period.setVisible(False)
            self.period_label.setVisible(False)

        # Tabs ---------------------------------------------------------------------------------
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setStyleSheet("QTabWidget::pane { border: none; background: #F5F7F6; }"
                                "QTabBar { background: white; border-bottom: 1px solid #DFE6E2; }"
                                "QTabBar::tab { padding: 10px 20px; }"
                                "QTabBar::tab:first { margin-left: 12px; }")
        self.tab_keys: list[str] = []
        self.overview = DashboardPage(ctx, self.filters, self.drill)
        self._add_tab("overview", self.overview, "Overview")
        if self.show_sales:
            for kind, label in (("salesperson", "Salespeople"), ("product", "Products"),
                                ("customer", "Customers"), ("department", "Departments")):
                if kind == "salesperson" and not self.show_all:
                    continue
                self._add_tab(kind, ExplorerTab(ctx, kind, self.filters, self.drill), label)
        if ctx.can(Perm.VIEW_STOCK):
            self._add_tab("warehouse", WarehouseTab(ctx, self.filters, self.drill), "Warehouses")
        self.dirty: set[int] = set()
        lay.addWidget(self.tabs, 1)

        self.statusBar().showMessage(f"Connected to {describe_url(get_database_url())} (read-only)  ·  "
                                     f"Version {APP_VERSION}")
        self._load_filters()
        self.period.currentIndexChanged.connect(self._period_changed)
        for w in (self.dept, self.salesperson):
            w.currentIndexChanged.connect(lambda _i: self.refresh())
        for w in (self.date_from, self.date_to):
            w.dateChanged.connect(lambda _d: self.period.currentData() == "custom" and self.refresh())
        self.tabs.currentChanged.connect(self._tab_changed)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start(REFRESH_MS)
        self.refresh()

    # -- filters ----------------------------------------------------------------------------
    def _add_tab(self, key: str, page, label: str) -> None:
        self.tab_keys.append(key)
        self.tabs.addTab(page, label)

    def _load_filters(self) -> None:
        data = run_service(self, lambda s: (
            [(d.name, d.id) for d in list_departments(s)],
            [(u.full_name, u.id) for u in list_salespeople(s, include_inactive=True)]))
        if data is None:
            return
        for combo, items, all_label in [(self.dept, data[0], "All departments"),
                                        (self.salesperson, data[1], "All salespeople")]:
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(all_label, None)
            for text, val in items:
                combo.addItem(text, val)
            combo.blockSignals(False)

    def filters(self) -> dict:
        custom = self.period.currentData() == "custom"
        return {"period_key": self.period.currentData(),
                "start": date_value(self.date_from) if custom else None,
                "end": date_value(self.date_to) if custom else None,
                "department_id": self.dept.currentData() if self.show_sales else None,
                "salesperson_id": self.salesperson.currentData() if self.show_all else None}

    def _period_changed(self) -> None:
        custom = self.period.currentData() == "custom"
        for w in (self.from_label, self.date_from, self.to_label, self.date_to):
            w.setVisible(custom)
        self.refresh()

    # -- navigation ---------------------------------------------------------------------------
    def drill(self, kind: str, arg=None) -> None:
        """Open tab ``kind`` showing entity ``arg`` (None = just the tab, "owed" = by amount owed)."""
        if kind not in self.tab_keys:
            return
        self._push()
        self._open(self.tab_keys.index(kind), arg)

    def _push(self) -> None:
        i = self.tabs.currentIndex()
        self.history.append((i, getattr(self.tabs.currentWidget(), "current", None)))
        self.history = self.history[-50:]
        self.back_btn.setEnabled(True)

    def _open(self, index: int, arg) -> None:
        page = self.tabs.widget(index)
        if hasattr(page, "open"):
            page.open(arg)
        self.dirty.add(index)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(index)
        self.tabs.blockSignals(False)
        self._refresh_current()

    def back(self) -> None:
        if not self.history:
            return
        index, key = self.history.pop()
        self.back_btn.setEnabled(bool(self.history))
        self._open(index, key)

    def _tab_changed(self, index: int) -> None:
        if self._last_tab is not None and self._last_tab != index:
            self.history.append((self._last_tab, getattr(self.tabs.widget(self._last_tab), "current", None)))
            self.back_btn.setEnabled(True)
        self._refresh_current()

    _last_tab: int | None = None

    def _refresh_current(self) -> None:
        i = self.tabs.currentIndex()
        self._last_tab = i
        if i in self.dirty:
            self.dirty.discard(i)
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self.tabs.widget(i).refresh()
            finally:
                QApplication.restoreOverrideCursor()

    def refresh(self) -> None:
        """Reload figures: the visible tab now, the others when they are next opened."""
        self.dirty = set(range(self.tabs.count()))
        self._refresh_current()
        self.updated.setText(f"Updated {dt.datetime.now():%H:%M}")

    def _auto_refresh(self) -> None:
        if QApplication.activeModalWidget() is None:
            self.refresh()

    # -- meeting tools --------------------------------------------------------------------------
    def set_presentation(self, on: bool) -> None:
        self.presenting = on
        self.present_btn.setText("Exit presentation" if on else "Presentation mode")
        for w in (self.top, self.statusBar()):
            w.setVisible(not on)
        if on:
            self._was_max = self.isMaximized()
            self.showFullScreen()
        elif self.isFullScreen():
            self.showMaximized() if getattr(self, "_was_max", False) else self.showNormal()
        self.overview.set_presenting(on)
        self.dirty.add(self.tab_keys.index("overview"))
        self._refresh_current()

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key_Escape and self.presenting:
            self.set_presentation(False)
            return
        super().keyPressEvent(e)

    def export_pdf(self) -> None:
        page = self.tabs.currentWidget()
        content = getattr(page, "content", None)
        if content is None:
            return
        key = self.tab_keys[self.tabs.currentIndex()]
        default = f"Dashboard_{key}_{_today():%Y-%m-%d}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Export to PDF", default, "PDF files (*.pdf)")
        if path:
            self.render_pdf(path)

    def render_pdf(self, path: str) -> None:
        page = self.tabs.currentWidget()
        f = self.filters()
        scope = [self.period.currentText() if f["period_key"] != "custom"
                 else f"{f['start']:%d %b %Y} – {f['end']:%d %b %Y}"]
        if f["department_id"]:
            scope.append(self.dept.currentText())
        if f["salesperson_id"]:
            scope.append(self.salesperson.currentText())
        header = page.pdf_header()
        if not isinstance(page, DashboardPage) and self.tab_keys[self.tabs.currentIndex()] != "warehouse":
            header += " – " + ", ".join(scope)
        render_widget_pdf(page.content, path, f"{header} – printed {_today():%d %b %Y}")

    # -- account ---------------------------------------------------------------------------------
    def _password(self) -> None:
        # Password changes need a writable connection for this one action.
        url = db._url
        db.init_engine(url)
        try:
            ChangePasswordDialog(self.ctx.user, parent=self).exec()
        finally:
            db.init_engine(url, read_only=True)

    def _logout(self) -> None:
        self.timer.stop()
        self.logout_requested = True
        self.close()


def run() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("EOS Dashboard")
    app.setOrganizationName("Eucalyptus Co.Ltd")
    app.setWindowIcon(QIcon(str(resource_path("assets", "icon.ico" if sys.platform == "win32" else "icon.png"))))
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Eucalyptus.Dashboard")
        except Exception:  # noqa: BLE001
            pass
    while True:
        db.init_engine()                 # writable just for sign-in (records the login)
        dlg = LoginDialog(dashboard=True)
        if not dlg.exec() or dlg.user is None:
            return 0
        ctx = AppContext(dlg.user)
        try:
            ctx.reload_settings()
        except Exception:  # noqa: BLE001
            pass
        db.set_read_only()
        win = DashboardWindow(ctx)
        win.show()
        app.exec()
        if not win.logout_requested:
            return 0
