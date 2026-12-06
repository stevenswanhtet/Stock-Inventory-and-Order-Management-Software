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
APP_VERSION = "1.0.0"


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


def get_database_url() -> str:
    env = os.environ.get("ECL_DATABASE_URL")
    if env:
        return env
    url = load_config().get("database", "database_url", fallback="").strip()
    return url or default_sqlite_url()


def save_database_url(url: str) -> None:
    cfg = load_config()
    cfg.set("database", "database_url", url)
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
