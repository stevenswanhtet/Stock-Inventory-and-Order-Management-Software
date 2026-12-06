"""Qt application bootstrap."""
from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import db
from ..config import APP_TITLE, resource_path
from .login import LoginDialog
from .main_window import MainWindow
from .style import QSS
from .widgets import AppContext


def run() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName("Eucalyptus Co.Ltd")
    app.setWindowIcon(QIcon(str(resource_path("assets", "icon.ico" if sys.platform == "win32" else "icon.png"))))
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    if sys.platform == "win32":  # taskbar icon instead of the Python one
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Eucalyptus.Inventory")
        except Exception:  # noqa: BLE001
            pass
    db.init_engine()

    # Each pass: sign in, run the main window. "Log out" closes the window and
    # loops back to the sign-in screen; closing the window any other way exits.
    while True:
        dlg = LoginDialog()
        if not dlg.exec() or dlg.user is None:
            return 0
        ctx = AppContext(dlg.user)
        try:
            ctx.reload_settings()
        except Exception:  # noqa: BLE001 - defaults are fine if settings can't load
            pass
        win = MainWindow(ctx)
        win.show()
        app.exec()
        if not win.logout_requested:
            return 0
