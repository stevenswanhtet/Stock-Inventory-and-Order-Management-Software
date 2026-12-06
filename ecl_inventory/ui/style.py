"""Application look and feel (brand green taken from the ECL logo)."""
from ..config import resource_path

_DOWN = resource_path("assets", "chevron-down.svg").as_posix()
_UP = resource_path("assets", "chevron-up.svg").as_posix()

BRAND = "#01713E"
BRAND_DARK = "#0B3D24"
BRAND_LIGHT = "#E8F3EC"
WARN_BG = "#FFF4D6"
DANGER_BG = "#FDE2E1"
OK_BG = "#E3F4E8"
MUTED = "#5F6B66"

STATUS_COLOURS = {
    # sales / purchase orders
    "DRAFT": "#6B7280", "APPROVED": "#1D4ED8", "PICKED": "#7C3AED", "DISPATCHED": "#B45309",
    "INVOICED": BRAND, "CANCELLED": "#9CA3AF", "PARTIALLY RECEIVED": "#B45309", "RECEIVED": BRAND,
    # invoices
    "UNPAID": "#1D4ED8", "PARTIALLY PAID": "#B45309", "OVERDUE": "#B91C1C", "PAID": BRAND,
}

QSS = f"""
* {{ font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; font-size: 10pt; }}
QMainWindow, QDialog {{ background: #F7F9F8; }}
#Sidebar {{ background: {BRAND_DARK}; border: none; }}
#Sidebar QListWidget {{ background: transparent; border: none; color: #DDEBE3; outline: 0; }}
#Sidebar QListWidget::item {{ padding: 9px 16px; border-left: 3px solid transparent; }}
#Sidebar QListWidget::item:selected {{ background: rgba(255,255,255,0.10); color: white;
    border-left: 3px solid #6FCF97; }}
#Sidebar QListWidget::item:hover:!selected {{ background: rgba(255,255,255,0.05); }}
#SidebarTitle {{ color: white; font-size: 12pt; font-weight: 600; }}
#SidebarSub {{ color: #A9C7B6; font-size: 8.5pt; }}
#TopBar {{ background: white; border-bottom: 1px solid #DCE5E0; }}
#PageTitle {{ font-size: 16pt; font-weight: 600; color: {BRAND_DARK}; }}
#UserLabel {{ color: {MUTED}; }}
QPushButton {{ background: white; border: 1px solid #C9D6CF; border-radius: 5px; padding: 6px 14px;
    color: #1F2A24; }}
QPushButton:hover {{ background: {BRAND_LIGHT}; border-color: {BRAND}; }}
QPushButton:disabled {{ color: #A0AAA5; background: #F1F4F2; border-color: #E0E6E3; }}
QPushButton#Primary {{ background: {BRAND}; color: white; border-color: {BRAND}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #015E33; }}
QPushButton#Primary:disabled {{ background: #9DC4AF; border-color: #9DC4AF; }}
QPushButton#Danger {{ color: #B91C1C; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit, QTextEdit {{
    background: white; border: 1px solid #C9D6CF; border-radius: 4px; padding: 4px 6px; }}
QComboBox {{ padding-right: 22px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 20px;
    border: none; }}
QComboBox::down-arrow {{ image: url("{_DOWN}"); width: 10px; height: 6px; }}
QSpinBox, QDoubleSpinBox, QDateEdit {{ padding-right: 18px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{ subcontrol-origin: border;
    subcontrol-position: top right; width: 18px; border: none; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{ subcontrol-origin: border;
    subcontrol-position: bottom right; width: 18px; border: none; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow {{ image: url("{_UP}"); width: 8px; height: 5px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow {{ image: url("{_DOWN}"); width: 8px; height: 5px; }}
QDateEdit::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 20px; border: none; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus,
QPlainTextEdit:focus {{ border-color: {BRAND}; }}
QTableWidget, QTableView {{ background: white; border: 1px solid #DCE5E0; gridline-color: #EEF2F0;
    selection-background-color: #CDE7D7; selection-color: black; alternate-background-color: #F8FBF9; }}
QHeaderView::section {{ background: #EEF4F0; border: none; border-bottom: 1px solid #DCE5E0;
    padding: 6px; font-weight: 600; color: {BRAND_DARK}; }}
QTabWidget::pane {{ border: 1px solid #DCE5E0; background: white; }}
QTabBar::tab {{ padding: 7px 16px; background: #EEF4F0; border: 1px solid #DCE5E0; border-bottom: none; }}
QTabBar::tab:selected {{ background: white; color: {BRAND}; font-weight: 600; }}
QGroupBox {{ border: 1px solid #DCE5E0; border-radius: 6px; margin-top: 14px; padding-top: 6px;
    background: white; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {BRAND}; font-weight: 600; }}
#Card {{ background: white; border: 1px solid #DCE5E0; border-radius: 8px; }}
#CardValue {{ font-size: 20pt; font-weight: 600; color: {BRAND_DARK}; }}
#CardLabel {{ color: {MUTED}; }}
#Hint {{ color: {MUTED}; font-size: 9pt; }}
#ErrorLabel {{ color: #B91C1C; }}
QStatusBar {{ background: white; color: {MUTED}; }}
"""
