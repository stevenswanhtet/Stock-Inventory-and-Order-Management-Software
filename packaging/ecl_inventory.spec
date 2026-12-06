# PyInstaller build spec.   Run from the repository root:
#     pyinstaller packaging/ecl_inventory.spec --noconfirm
# Output: dist/EucalyptusInventory/EucalyptusInventory.exe
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
icon = str(ROOT / "ecl_inventory" / "assets" / "icon.ico")

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "ecl_inventory" / "assets"), "ecl_inventory/assets")],
    hiddenimports=[
        "sqlalchemy.dialects.postgresql.psycopg",
        "sqlalchemy.dialects.sqlite",
        "psycopg_binary",
    ],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick",
              "PySide6.QtQml", "PySide6.QtMultimedia"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="EucalyptusInventory",
    icon=icon,
    console=False,          # GUI app: no black console window
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="EucalyptusInventory")
