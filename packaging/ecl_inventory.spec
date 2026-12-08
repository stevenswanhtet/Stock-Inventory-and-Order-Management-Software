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
    datas=[(str(ROOT / "ecl_inventory" / "assets"), "ecl_inventory/assets"),
           (str(ROOT / "ecl_inventory" / "fonts"), "ecl_inventory/fonts"),
           (str(ROOT / "docs" / "User-Guide.pdf"), "ecl_inventory/docs")],
    hiddenimports=[
        "sqlalchemy.dialects.postgresql.psycopg",
        "sqlalchemy.dialects.sqlite",
        "psycopg_binary",
        "uharfbuzz",
    ],
    excludes=["tkinter", "PySide6.QtCharts", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick",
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
# The separate read-only dashboard app for Managers and Admins (same code, chosen by name).
dash = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="EOSDashboard",
    icon=icon,
    console=False,
    upx=False,
)
if MAC:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="EucalyptusInventory")
    coll_dash = COLLECT(dash, a.binaries, a.datas, strip=False, upx=False, name="EOSDashboard")
else:   # Windows: everything in one folder, so the installer gives both a Start menu entry
    coll = COLLECT(exe, *extra, dash, a.binaries, a.datas, strip=False, upx=False,
                   name="EucalyptusInventory")
if MAC:
    app = BUNDLE(
        coll,
        name="EucalyptusInventory.app",
        icon=icon,
        bundle_identifier="com.eucalyptus.inventory",
        info_plist={
            "CFBundleDisplayName": "Eucalyptus Inventory",
            "CFBundleShortVersionString": "0.2.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
    dash_app = BUNDLE(
        coll_dash,
        name="EOS Dashboard.app",
        icon=icon,
        bundle_identifier="com.eucalyptus.dashboard",
        info_plist={
            "CFBundleDisplayName": "EOS Dashboard",
            "CFBundleShortVersionString": "0.2.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
