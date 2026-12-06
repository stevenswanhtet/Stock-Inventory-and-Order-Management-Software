"""EOS Dashboard: a separate, read-only app for Managers and Admins.

It signs in against the same live database as the Inventory app, then reconnects with
writes refused, so nothing in this app can change business records.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                               QVBoxLayout, QWidget)

from .. import db
from ..config import APP_VERSION, get_database_url, resource_path
from .login import ChangePasswordDialog, LoginDialog, describe_url
from .pages.dashboard import DashboardPage
from .style import QSS
from .widgets import AppContext, guide_button, training_banner

REFRESH_MS = 5 * 60 * 1000          # meeting screens: fresh figures every 5 minutes


class DashboardWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.logout_requested = False
        self.setWindowTitle(f"EOS Dashboard – {ctx.company_name}")
        self.resize(1400, 880)
        self.setMinimumSize(1000, 640)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.setCentralWidget(central)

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
        refresh = QPushButton("Refresh")
        refresh.setShortcut("F5")
        refresh.setToolTip("Reload the latest figures (F5). Also refreshes every 5 minutes.")
        refresh.clicked.connect(self.refresh)
        pw = QPushButton("Change password")
        pw.clicked.connect(self._password)
        out = QPushButton("Sign out")
        out.clicked.connect(self._logout)
        for b in (guide_button(), refresh, pw, out):
            tl.addWidget(b)
        lay.addWidget(self.top)
        self.banner = training_banner() if ctx.training else None
        if self.banner:
            lay.addWidget(self.banner)

        self.page = DashboardPage(ctx, None, self.set_presentation)
        lay.addWidget(self.page, 1)
        self.statusBar().showMessage(f"Connected to {describe_url(get_database_url())} (read-only)  |  "
                                     f"Signed in as {ctx.user.full_name} ({ctx.user.role.label})  |  "
                                     f"Version {APP_VERSION}")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)
        self.refresh()

    def refresh(self) -> None:
        from datetime import datetime
        self.page.refresh()
        self.updated.setText(f"Updated {datetime.now():%H:%M}")

    def set_presentation(self, on: bool) -> None:
        for w in (self.top, self.statusBar()):
            w.setVisible(not on)
        if on:
            self._was_max = self.isMaximized()
            self.showFullScreen()
        elif self.isFullScreen():
            self.showMaximized() if getattr(self, "_was_max", False) else self.showNormal()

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
