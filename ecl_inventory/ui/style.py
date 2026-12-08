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
    "CLOSED SHORT": "#6B7280",
    # supplier returns
    "Awaiting refund": "#B91C1C", "Refunded": BRAND, "Credit from supplier": "#1D4ED8",
    "Replaced": BRAND, "Credit used": "#6B7280",
    # invoices
    "UNPAID": "#1D4ED8", "PARTIALLY PAID": "#B45309", "OVERDUE": "#B91C1C", "PAID": BRAND,
}

BORDER = "#DFE6E2"
SURFACE = "#F5F7F6"

QSS = f"""
* {{ font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; font-size: 11pt; color: #1F2A24; }}
QMainWindow, QDialog {{ background: {SURFACE}; }}
QToolTip {{ background: #1F2A24; color: white; border: none; padding: 5px 8px; border-radius: 4px; }}

/* Sidebar */
#Sidebar {{ background: {BRAND_DARK}; border: none; }}
#Sidebar QListWidget {{ background: transparent; border: none; outline: 0; }}
#Sidebar QListWidget::item {{ color: #D5E5DB; padding: 7px 18px; margin: 1px 10px; border-radius: 6px; }}
#Sidebar QListWidget::item:selected {{ background: rgba(255,255,255,0.14); color: white; }}
#Sidebar QListWidget::item:hover:!selected {{ background: rgba(255,255,255,0.06); }}
#SidebarTitle {{ color: white; font-size: 13pt; font-weight: 600; }}
#SidebarSub {{ color: #A9C7B6; font-size: 9.5pt; }}

/* Top bar */
#TopBar {{ background: white; border-bottom: 1px solid {BORDER}; }}
#PageTitle {{ font-size: 16pt; font-weight: 600; color: {BRAND_DARK}; }}
#SectionTitle {{ font-weight: 600; color: {BRAND_DARK}; padding-top: 2px; }}
#UserLabel {{ color: {MUTED}; }}
QPushButton#TopButton, QToolButton#TopButton {{ background: transparent; border: 1px solid transparent;
    border-radius: 6px; padding: 6px 12px; color: #33433A; }}
QPushButton#TopButton:hover, QToolButton#TopButton:hover {{ background: {BRAND_LIGHT}; }}
QToolButton#TopButton::menu-indicator {{ image: url("{_DOWN}"); width: 9px; height: 6px;
    subcontrol-position: right center; right: 6px; }}
QToolButton#TopButton {{ padding-right: 24px; }}
QMenu {{ background: white; border: 1px solid {BORDER}; border-radius: 6px; padding: 4px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: {BRAND_LIGHT}; color: {BRAND_DARK}; }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}

/* Buttons */
QPushButton {{ background: white; border: 1px solid #D3DCD7; border-radius: 6px; padding: 6px 14px; }}
QPushButton:hover {{ background: {BRAND_LIGHT}; border-color: #A8CDB8; }}
QPushButton:pressed {{ background: #D6EADF; }}
QPushButton:disabled {{ color: #A9B3AE; background: transparent; border-color: #E6ECE9; }}
QPushButton#Primary {{ background: {BRAND}; color: white; border-color: {BRAND}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #015E33; }}
QPushButton#Primary:disabled {{ background: #A9CDB9; border-color: #A9CDB9; color: white; }}
QPushButton#Danger {{ color: #B91C1C; }}
QPushButton#Danger:hover {{ background: #FDECEC; border-color: #F3B4B4; }}
QPushButton#Danger:disabled {{ color: #A9B3AE; background: transparent; border-color: #E6ECE9; }}

/* Inputs */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit, QTextEdit {{
    background: white; border: 1px solid #D3DCD7; border-radius: 6px; padding: 5px 8px;
    selection-background-color: #CDE7D7; selection-color: black; }}
QComboBox {{ padding-right: 24px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 22px;
    border: none; }}
QComboBox::down-arrow {{ image: url("{_DOWN}"); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid {BORDER}; outline: 0;
    selection-background-color: {BRAND_LIGHT}; selection-color: {BRAND_DARK}; }}
QSpinBox, QDoubleSpinBox, QDateEdit {{ padding-right: 18px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{ subcontrol-origin: border;
    subcontrol-position: top right; width: 18px; border: none; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{ subcontrol-origin: border;
    subcontrol-position: bottom right; width: 18px; border: none; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow {{ image: url("{_UP}"); width: 8px; height: 5px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow {{ image: url("{_DOWN}"); width: 8px; height: 5px; }}
QDateEdit::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 20px; border: none; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus,
QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {BRAND}; }}
QCheckBox {{ spacing: 7px; }}

/* Tables */
QTableWidget, QTableView {{ background: white; border: 1px solid {BORDER}; border-radius: 8px;
    gridline-color: transparent; selection-background-color: #DCEFE3; selection-color: black;
    alternate-background-color: #FAFBFA; outline: 0; }}
QTableView::item {{ padding: 0 8px; border-bottom: 1px solid #EEF2F0; }}
QTableView::item:selected {{ background: #DCEFE3; color: black; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: #F3F6F4; border: none; border-bottom: 1px solid {BORDER};
    padding: 8px 8px; font-weight: 600; color: #4A5A51; }}
QHeaderView::section:first {{ border-top-left-radius: 8px; }}
QTableCornerButton::section {{ background: #F3F6F4; border: none; }}

/* Scroll bars: thin and quiet */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: #C9D3CE; border-radius: 3px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: #A9B6AF; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* Tabs */
QTabWidget::pane {{ border: 1px solid {BORDER}; background: white; border-radius: 6px; }}
QTabBar::tab {{ padding: 8px 18px; background: transparent; border: none;
    border-bottom: 2px solid transparent; color: #4A5A51; }}
QTabBar::tab:selected {{ color: {BRAND}; font-weight: 600; border-bottom: 2px solid {BRAND}; }}
QTabBar::tab:hover:!selected {{ color: {BRAND_DARK}; }}

/* Cards and text */
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding-top: 8px;
    background: white; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {BRAND}; font-weight: 600; }}
#Card {{ background: white; border: 1px solid {BORDER}; border-radius: 10px; }}
#CardValue {{ font-size: 20pt; font-weight: 600; color: {BRAND_DARK}; }}
#CardLabel {{ color: {MUTED}; font-size: 10pt; }}
#Hint {{ color: {MUTED}; font-size: 10pt; }}
#ErrorLabel {{ color: #B91C1C; }}
QStatusBar {{ background: white; color: {MUTED}; border-top: 1px solid {BORDER}; font-size: 9.5pt; }}
QStatusBar QLabel {{ color: {MUTED}; font-size: 9.5pt; }}
QSplitter::handle {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
#DashContent {{ background: {SURFACE}; }}
"""
