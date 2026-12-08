"""Qt application bootstrap."""
from __future__ import annotations

import contextlib
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import db
from ..config import APP_TITLE, resource_path
from .login import LoginDialog
from .main_window import MainWindow
from .style import QSS
from .widgets import AppContext


def start_qt(name: str, windows_id: str) -> QApplication:
    """The QApplication with the company look and icon (shared by both apps)."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(name)
    app.setOrganizationName("Eucalyptus Co.Ltd")
    app.setWindowIcon(QIcon(str(resource_path("assets", "icon.ico" if sys.platform == "win32" else "icon.png"))))
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    if sys.platform == "win32":  # taskbar icon instead of the Python one
        with contextlib.suppress(Exception):
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(windows_id)
    return app


def open_context(user) -> AppContext:
    ctx = AppContext(user)
    with contextlib.suppress(Exception):     # defaults are fine if settings can't load
        ctx.reload_settings()
    return ctx


def run() -> int:
    app = start_qt(APP_TITLE, "Eucalyptus.Inventory")
    db.init_engine()

    # Each pass: sign in, run the main window. "Log out" closes the window and
    # loops back to the sign-in screen; closing the window any other way exits.
    while True:
        dlg = LoginDialog()
        if not dlg.exec() or dlg.user is None:
            return 0
        win = MainWindow(open_context(dlg.user))
        win.show()
        app.exec()
        if not win.logout_requested:
            return 0
