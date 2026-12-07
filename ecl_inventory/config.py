"""Application configuration.

The database connection string is resolved in this order:

1. The ``ECL_DATABASE_URL`` environment variable.
2. ``database_url`` in the ``[database]`` section of the config file.
3. A local SQLite file (demo / single-user mode only).

The config file lives in ``%APPDATA%\\EucalyptusInventory\\config.ini`` on
Windows and ``~/.config/EucalyptusInventory/config.ini`` elsewhere. It can be
edited from the login screen ("Connection settings...").
"""
from __future__ import annotations

import configparser
import os
import sys
from pathlib import Path

APP_NAME = "EucalyptusInventory"
APP_TITLE = "Eucalyptus Co.Ltd - Inventory & Orders"
APP_VERSION = "0.2.0"


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_file() -> Path:
    return Path(os.environ.get("ECL_CONFIG_FILE", config_dir() / "config.ini"))


def default_sqlite_url() -> str:
    return f"sqlite:///{(config_dir() / 'local_demo.db').as_posix()}"


def load_config() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    path = config_file()
    if path.exists():
        cfg.read(path, encoding="utf-8")
    if not cfg.has_section("database"):
        cfg.add_section("database")
    return cfg


# --- Protecting the saved connection on Windows -------------------------------
# On Windows the connection (which contains the database password) is encrypted with the
# signed-in Windows user's key (DPAPI), so copying config.ini to another PC or reading it in
# Notepad does not reveal the password. Elsewhere it is stored as plain text.

def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):  # UI_FORBIDDEN
        raise OSError("Windows could not encrypt/decrypt the saved connection.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect_text(text: str) -> str | None:
    if not sys.platform.startswith("win"):
        return None
    import base64
    try:
        return base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode("ascii")
    except Exception:  # noqa: BLE001 - fall back to plain text rather than lose the setting
        return None


def unprotect_text(value: str) -> str | None:
    import base64
    try:
        return _dpapi(base64.b64decode(value), False).decode("utf-8")
    except Exception:  # noqa: BLE001
        return None


def get_database_url() -> str:
    env = os.environ.get("ECL_DATABASE_URL")
    if env:
        return env
    cfg = load_config()
    protected = cfg.get("database", "database_url_protected", fallback="").strip()
    if protected and sys.platform.startswith("win"):
        url = unprotect_text(protected)
        if url:
            return url
    url = cfg.get("database", "database_url", fallback="").strip()
    return url or default_sqlite_url()


def save_database_url(url: str) -> None:
    cfg = load_config()
    protected = protect_text(url)
    if protected:
        cfg.set("database", "database_url_protected", protected)
        cfg.remove_option("database", "database_url")
    else:
        cfg.set("database", "database_url", url)
        cfg.remove_option("database", "database_url_protected")
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        cfg.write(fh)


def user_guide_path() -> Path:
    """The PDF user guide: bundled with the app, or docs/ when running from source."""
    bundled = resource_path("docs", "User-Guide.pdf")
    if bundled.exists():
        return bundled
    return Path(__file__).resolve().parent.parent / "docs" / "User-Guide.pdf"


def resource_path(*parts: str) -> Path:
    """Path to a bundled resource, working both from source and PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath("ecl_inventory", *parts)
