# PyInstaller build spec.   Run from the repository root:
#     pyinstaller packaging/ecl_inventory.spec --noconfirm
# Output on Windows: dist/EucalyptusInventory/EucalyptusInventory.exe
# Output on macOS:   dist/EucalyptusInventory.app
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
MAC = sys.platform == "darwin"
icon = str(ROOT / "packaging" / "icon.icns") if MAC else str(ROOT / "ecl_inventory" / "assets" / "icon.ico")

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
# Console twin for administrator commands (setup-live, upgrade-db, init-db) on Windows,
# where the windowed app above cannot print to a Command Prompt.
extra = [] if MAC else [EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="EucalyptusInventoryAdmin",
    icon=icon,
    console=True,
    upx=False,
)]
coll = COLLECT(exe, *extra, a.binaries, a.datas, strip=False, upx=False, name="EucalyptusInventory")
if MAC:
    app = BUNDLE(
        coll,
        name="EucalyptusInventory.app",
        icon=icon,
        bundle_identifier="com.eucalyptus.inventory",
        info_plist={
            "CFBundleDisplayName": "Eucalyptus Inventory",
            "CFBundleShortVersionString": "1.1.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
