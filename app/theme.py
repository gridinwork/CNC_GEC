"""A single dark Qt stylesheet used across the whole app."""

ACCENT = "#3aa0ff"
BG = "#1e1f22"
BG_PANEL = "#26272b"
BG_INPUT = "#2d2e33"
FG = "#e2e3e5"
FG_DIM = "#9a9da3"
BORDER = "#3a3b40"
GOOD = "#4caf50"
WARN = "#ffb020"
BAD = "#e05252"

DARK_QSS = f"""
QWidget {{
    background-color: {BG};
    color: {FG};
    font-size: 11px;
}}
QMainWindow, QDialog {{
    background-color: {BG};
}}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 5px;
    margin-top: 8px;
    padding-top: 6px;
    font-weight: 600;
    color: {FG_DIM};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
}}
QDockWidget {{
    titlebar-close-icon: none;
    font-weight: 600;
    color: {FG_DIM};
}}
QDockWidget::title {{
    background-color: {BG_PANEL};
    padding: 4px 6px;
    border: 1px solid {BORDER};
}}
QPushButton {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 3px 8px;
}}
QToolButton {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 4px;
}}
QToolButton:hover {{
    border-color: {ACCENT};
}}
QToolButton:checked {{
    background-color: {ACCENT};
    color: #0b1320;
}}
QPushButton:hover {{
    border-color: {ACCENT};
}}
QPushButton:pressed {{
    background-color: {BG_INPUT};
}}
QPushButton:disabled {{
    color: {FG_DIM};
}}
QPushButton#primary {{
    background-color: {ACCENT};
    color: #0b1320;
    font-weight: 600;
    border: none;
}}
QPushButton#danger {{
    background-color: {BAD};
    color: white;
    border: none;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QListWidget, QTableWidget {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 3px;
    selection-background-color: {ACCENT};
}}
QHeaderView::section {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    padding: 4px;
}}
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 4px;
}}
QTabBar::tab {{
    background: {BG_PANEL};
    padding: 6px 14px;
    border: 1px solid {BORDER};
    border-bottom: none;
}}
QTabBar::tab:selected {{
    background: {ACCENT};
    color: #0b1320;
}}
QProgressBar {{
    border: 1px solid {BORDER};
    border-radius: 4px;
    text-align: center;
    background-color: {BG_INPUT};
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
}}
QScrollBar:vertical {{
    background: {BG};
    width: 12px;
}}
QScrollBar::handle:vertical {{
    background: {BG_PANEL};
    border-radius: 5px;
    min-height: 20px;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
}}
QStatusBar {{
    background-color: {BG_PANEL};
}}
QLabel#dro {{
    font-family: Consolas, monospace;
    font-size: 15px;
    color: {ACCENT};
}}
QLabel#droSmall {{
    font-family: Consolas, monospace;
    font-size: 12px;
    color: {FG_DIM};
}}
QLabel#stateBadge {{
    font-weight: 700;
    padding: 3px 8px;
    border-radius: 4px;
    font-size: 12px;
}}
QLabel#sectionLabel {{
    color: {FG_DIM};
    font-weight: 600;
}}
"""
