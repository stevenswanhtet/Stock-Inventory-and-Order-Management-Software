"""Login, database connection settings, first-run setup and password change."""
from __future__ import annotations

import datetime as dt
from urllib.parse import quote_plus, unquote, urlsplit

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)
from sqlalchemy import inspect, text

from .. import clock, db
from ..config import APP_VERSION, get_database_url, resource_path, save_database_url
from ..security import CurrentUser, Perm
from ..services import users
from ..services.common import ServiceError
from .widgets import primary_button, show_error


def _describe(delta: dt.timedelta) -> str:
    mins = abs(delta).total_seconds() / 60
    if mins >= 2 * 24 * 60:
        return f"{mins / 1440:.0f} days"
    if mins >= 120:
        return f"{mins / 60:.0f} hours"
    return f"{mins:.0f} minutes"


def describe_url(url: str) -> str:
    if url.startswith("sqlite"):
        return "Local demo database (this PC only)"
    p = urlsplit(url)
    return f"{p.hostname}:{p.port or 5432}/{p.path.lstrip('/')}"


class ConnectionDialog(QDialog):
    """Lets an admin point the app at the shared PostgreSQL server."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Database connection")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.kind = QComboBox()
        self.kind.addItem("Shared PostgreSQL server (recommended)", "pg")
        self.kind.addItem("Local demo database on this PC", "sqlite")
        self.host = QLineEdit()
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(5432)
        self.dbname = QLineEdit("ecl_inventory")
        self.user = QLineEdit("ecl_app")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.ssl = QComboBox()
        for mode in ["require", "verify-full", "prefer", "disable"]:
            self.ssl.addItem(mode, mode)
        self.ssl.setToolTip("Use 'require' (encrypted) for a cloud database. "
                            "'disable' is only for a server on the same office network.")
        form.addRow("Type", self.kind)
        form.addRow("Server host", self.host)
        form.addRow("Port", self.port)
        form.addRow("Database", self.dbname)
        form.addRow("DB user", self.user)
        form.addRow("DB password", self.pw)
        form.addRow("SSL mode", self.ssl)
        hint = QLabel("These are the database server credentials, not your personal login. "
                      "Your administrator will provide them.")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        form.addRow(hint)
        self._prefill(get_database_url())
        self.kind.currentIndexChanged.connect(self._toggle)
        self._toggle()
        bar = QHBoxLayout()
        test = QPushButton("Test connection")
        test.clicked.connect(self._test)
        bar.addWidget(test)
        bar.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        bar.addWidget(bb)
        form.addRow(bar)

    def _prefill(self, url: str) -> None:
        if url.startswith("sqlite"):
            self.kind.setCurrentIndex(1)
            return
        p = urlsplit(url)
        self.host.setText(p.hostname or "")
        self.port.setValue(p.port or 5432)
        self.dbname.setText(p.path.lstrip("/"))
        self.user.setText(unquote(p.username or ""))
        self.pw.setText(unquote(p.password or ""))
        if "sslmode=" in (p.query or ""):
            mode = p.query.split("sslmode=")[1].split("&")[0]
            self.ssl.setCurrentIndex(max(self.ssl.findData(mode), 0))

    def _toggle(self):
        pg = self.kind.currentData() == "pg"
        for w in (self.host, self.port, self.dbname, self.user, self.pw, self.ssl):
            w.setEnabled(pg)

    def url(self) -> str:
        if self.kind.currentData() == "sqlite":
            from ..config import default_sqlite_url
            return default_sqlite_url()
        # Strip spaces: a password copied from a window often brings one along.
        return (f"postgresql+psycopg://{quote_plus(self.user.text().strip())}:"
                f"{quote_plus(self.pw.text().strip())}@{self.host.text().strip()}:{self.port.value()}/"
                f"{self.dbname.text().strip()}?sslmode={self.ssl.currentData()}")

    def _test(self) -> bool:
        try:
            eng = db.make_engine(self.url())
            with eng.connect() as c:
                c.execute(text("SELECT 1"))
            eng.dispose()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Connection failed", str(exc).splitlines()[0][:400])
            return False
        QMessageBox.information(self, "Connection OK", "Connected to the database successfully.")
        return True

    def _save(self):
        if self.kind.currentData() == "pg" and not self.host.text().strip():
            QMessageBox.warning(self, "Missing host", "Enter the database server host name.")
            return
        save_database_url(self.url())
        db.init_engine(self.url())
        self.accept()


class FirstRunDialog(QDialog):
    """Shown when the database is empty: creates tables and the first Admin."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("First-time setup")
        self.setMinimumWidth(440)
        form = QFormLayout(self)
        intro = QLabel("This database has not been set up yet. Create the first <b>Admin</b> "
                       "account. You can add other users after logging in.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.username = QLineEdit("admin")
        self.full = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        form.addRow("Username", self.username)
        form.addRow("Full name", self.full)
        form.addRow("Password", self.pw)
        form.addRow("Confirm password", self.pw2)
        from PySide6.QtWidgets import QCheckBox
        self.training = QCheckBox("Fill with sample data (to try out the software)")
        self.training.setToolTip("Adds sample staff, products, customers, suppliers and a year of sales. "
                                 "Use only for a trial database, never the live one. Every sample "
                                 "login uses the password test1234.")
        self.training.toggled.connect(self._sample_toggled)
        form.addRow(self.training)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Create database && admin")
        bb.accepted.connect(self._go)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _sample_toggled(self, on: bool) -> None:
        """Trial databases use one easy password for every login, the admin's included."""
        from ..seed import DEMO_PASSWORD
        for w in (self.pw, self.pw2):
            if on and not w.text():
                w.setText(DEMO_PASSWORD)
            elif not on and w.text() == DEMO_PASSWORD:
                w.clear()

    def _go(self):
        if self.pw.text() != self.pw2.text():
            QMessageBox.warning(self, "Passwords differ", "The two passwords do not match.")
            return
        from ..seed import bootstrap
        try:
            db.create_schema()
            from ..seed import DEMO_PASSWORD, DEMO_STAFF, load_demo_data
            with db.session_scope() as s:
                admin = bootstrap(s, self.username.text(), self.pw.text(),
                                  self.full.text().strip() or "System Administrator")
                if self.training.isChecked():
                    load_demo_data(s, admin)
        except ServiceError as exc:
            QMessageBox.warning(self, "Cannot create admin", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            show_error(self, "Setup failed", exc)
            return
        msg = "Setup complete. Please log in."
        if self.training.isChecked():
            msg += ("\n\nSample logins (password " + DEMO_PASSWORD + "):\n"
                    + "\n".join(f"  {u}  –  {n}" for u, n, _r in DEMO_STAFF))
        QMessageBox.information(self, "Ready", msg)
        self.accept()


class UpgradeDialog(QDialog):
    """Upgrades the shared database after a new version is installed (instead of the
    ``upgrade-db`` command). Needs the owner (e.g. DigitalOcean doadmin) connection, which is
    used once and not saved."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Upgrade the shared database")
        self.setMinimumWidth(520)
        form = QFormLayout(self)
        intro = QLabel(
            "Paste the <b>owner connection string</b> from your database provider. On DigitalOcean: "
            "your database → <b>Overview → Connection details</b> → choose <b>Public network</b>, "
            "<b>Connection string</b>, database <b>ecl_inventory</b>, user <b>doadmin</b>. It starts "
            "with <i>postgresql://doadmin:</i>. It is used once and not saved.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.owner = QLineEdit()
        self.owner.setEchoMode(QLineEdit.Password)
        self.owner.setPlaceholderText("postgresql://doadmin:...@...:25060/ecl_inventory?sslmode=require")
        form.addRow("Owner connection", self.owner)
        from PySide6.QtWidgets import QCheckBox
        self.backup = QCheckBox("I have taken a backup of the database today")
        form.addRow(self.backup)
        warn = QLabel("Do this at a quiet time. Afterwards, update the app on every other PC the "
                      "same day: older versions will no longer open.")
        warn.setWordWrap(True)
        warn.setObjectName("Hint")
        form.addRow(warn)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Upgrade")
        bb.accepted.connect(self._go)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _go(self):
        if not self.owner.text().strip():
            QMessageBox.warning(self, "Missing connection", "Paste the owner connection string.")
            return
        if not self.backup.isChecked():
            QMessageBox.warning(self, "Backup first", "Take a backup first (Deployment Guide 5.2), "
                                "then tick the box.")
            return
        from ..live import upgrade_live
        app_url = db._url
        try:
            before, after = upgrade_live(self.owner.text())
        except SystemExit as exc:            # a malformed connection string
            QMessageBox.warning(self, "Cannot upgrade", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            show_error(self, "Upgrade failed", exc)
            return
        finally:
            db.init_engine(app_url)          # back to this PC's normal connection
        QMessageBox.information(self, "Database upgraded",
                                f"The database was upgraded from version {before} to {after}. "
                                "You can sign in now.")
        self.accept()


class ChangePasswordDialog(QDialog):
    def __init__(self, user: CurrentUser, forced: bool = False, parent=None):
        super().__init__(parent)
        self.user = user
        self.setWindowTitle("Change password")
        form = QFormLayout(self)
        if forced:
            msg = QLabel("Please choose a new password before continuing.")
            msg.setWordWrap(True)
            form.addRow(msg)
        self.old = QLineEdit()
        self.new = QLineEdit()
        self.new2 = QLineEdit()
        for w in (self.old, self.new, self.new2):
            w.setEchoMode(QLineEdit.Password)
        form.addRow("Current password", self.old)
        form.addRow("New password", self.new)
        form.addRow("Confirm new password", self.new2)
        hint = QLabel("At least 8 characters, including letters and numbers.")
        hint.setObjectName("Hint")
        form.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._go)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _go(self):
        if self.new.text() != self.new2.text():
            QMessageBox.warning(self, "Passwords differ", "The new passwords do not match.")
            return
        try:
            with db.session_scope() as s:
                users.change_own_password(s, self.user, self.old.text(), self.new.text())
        except ServiceError as exc:
            QMessageBox.warning(self, "Cannot change password", str(exc))
            return
        QMessageBox.information(self, "Done", "Your password has been changed.")
        self.accept()


class LoginDialog(QDialog):
    """``dashboard=True``: sign-in for the separate EOS Dashboard app. It never sets up or
    upgrades the database, and only users allowed to use the dashboard app get in."""

    def __init__(self, parent=None, dashboard: bool = False):
        super().__init__(parent)
        self.user: CurrentUser | None = None
        self.dashboard = dashboard
        self.setWindowTitle("EOS Dashboard - Sign in" if dashboard else "Eucalyptus Co.Ltd - Sign in")
        self.setFixedWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 24, 32, 20)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(resource_path("assets", "logo.png"))).scaledToHeight(
            120, Qt.SmoothTransformation))
        logo.setAlignment(Qt.AlignCenter)
        lay.addWidget(logo)
        title = QLabel("EOS Dashboard" if dashboard else "Inventory & Order Management")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 13pt; font-weight: 600; color: #0B3D24; margin: 8px 0 14px 0;")
        lay.addWidget(title)
        form = QFormLayout()
        self.username = QLineEdit()
        self.username.setPlaceholderText("Username")
        self.password = QLineEdit()
        self.password.setPlaceholderText("Password")
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow("Username", self.username)
        form.addRow("Password", self.password)
        lay.addLayout(form)
        self.error = QLabel()
        self.error.setObjectName("ErrorLabel")
        self.error.setWordWrap(True)
        lay.addWidget(self.error)
        self.login_btn = primary_button("Sign in")
        self.login_btn.setDefault(True)
        self.login_btn.clicked.connect(self._login)
        lay.addWidget(self.login_btn)
        self.conn_label = QLabel()
        self.conn_label.setObjectName("Hint")
        self.conn_label.setAlignment(Qt.AlignCenter)
        self.conn_label.setWordWrap(True)
        lay.addSpacing(6)
        lay.addWidget(self.conn_label)
        conn = QPushButton("Database connection settings...")
        conn.setFlat(True)
        conn.setStyleSheet("border: none; color: #01713E; text-decoration: underline;")
        conn.setCursor(Qt.PointingHandCursor)
        conn.clicked.connect(self._connection)
        lay.addWidget(conn, alignment=Qt.AlignCenter)
        ver = QLabel(f"Version {APP_VERSION}")
        ver.setObjectName("Hint")
        ver.setAlignment(Qt.AlignCenter)
        lay.addWidget(ver)
        self._update_conn()
        self.username.setFocus()

    def _update_conn(self):
        self.conn_label.setText("Database: " + describe_url(get_database_url()))

    def _connection(self):
        if ConnectionDialog(self).exec():
            self._update_conn()

    def _needs_setup(self) -> bool:
        insp = inspect(db.get_engine())
        if not insp.has_table("users"):
            return True
        with db.session_scope() as s:
            return users.user_count(s) == 0

    def _schema_ok(self) -> bool:
        """Make sure this version of the app and the database structure match."""
        try:
            db.check_schema()
            return True
        except db.SchemaMismatch as exc:
            older = (db.database_version() or 0) < db.SCHEMA_VERSION
            if older and db.is_local_sqlite():
                if self.dashboard:
                    QMessageBox.information(
                        self, "Database version",
                        "This PC's demo database is from an older version. Open the main "
                        "Inventory app and sign in once; it upgrades the database. Then open "
                        "the EOS Dashboard again.")
                    return False
                # The local demo database belongs to this PC: upgrade it in place.
                db.upgrade_schema()
                return True
            if older and not self.dashboard:
                box = QMessageBox(QMessageBox.Warning, "Database upgrade needed",
                                  "The shared database was made by an older version of the app "
                                  "and needs a one-time upgrade.\n\nOnly an administrator can do "
                                  "this. Staff: please ask your administrator.", parent=self)
                upgrade = box.addButton("Upgrade now (administrator)...", QMessageBox.AcceptRole)
                box.addButton(QMessageBox.Cancel)
                box.exec()
                return box.clickedButton() is upgrade and bool(UpgradeDialog(self).exec())
            QMessageBox.warning(self, "Database version", str(exc))
            return False

    def _login(self):
        self.error.clear()
        try:
            if self._needs_setup():
                if self.dashboard:
                    self.error.setText("This database has not been set up yet. Open the main "
                                       "Inventory app first.")
                elif FirstRunDialog(self).exec():
                    self.password.clear()
                return
            if not self._schema_ok():
                return
            with db.session_scope() as s:
                self.user = users.authenticate(s, self.username.text(), self.password.text())
                forced = users.must_change_password(s, self.user.id)
                skew = clock.sync(s)
        except users.AuthenticationError as exc:
            self.error.setText(str(exc))
            self.password.selectAll()
            self.password.setFocus()
            return
        except Exception as exc:  # noqa: BLE001
            self.error.setText("Cannot reach the database. Check your network connection or "
                               "click 'Connection...'.")
            show_error(self, "Database connection failed", exc)
            return
        if self.dashboard and not self.user.can(Perm.USE_DASHBOARD_APP):
            self.user = None
            self.error.setText("The EOS Dashboard is for Managers and Admins. Please use the main "
                               "Inventory app, where you can see your own figures.")
            return
        if abs(skew) > dt.timedelta(minutes=5):
            QMessageBox.information(
                self, "PC clock is wrong",
                f"This PC's clock is about {_describe(skew)} {'behind' if skew > dt.timedelta(0) else 'ahead of'} "
                "the correct time. The app will use the correct time, but please ask for the PC's "
                "date and time to be fixed (Windows: Settings > Time & language > Set time automatically).")
        if forced and not ChangePasswordDialog(self.user, forced=True, parent=self).exec():
            self.user = None
            return
        self.accept()
