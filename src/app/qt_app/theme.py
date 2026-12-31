"""Modern Midnight Obsidian QSS theme for the PySide6 AI Control Center."""

from __future__ import annotations

PALETTE = {
    "bg": "#0F111A",
    "sidebar": "#161925",
    "card": "#1C2030",
    "card_alt": "#22273B",
    "border": "#2A3045",
    "border_strong": "#3B4261",
    "primary": "#6366F1",
    "primary_hover": "#818CF8",
    "primary_pressed": "#4F46E5",
    "cyan": "#22D3EE",
    "emerald": "#34D399",
    "amber": "#F59E0B",
    "rose": "#FB7185",
    "rose_dark": "#4C1D2E",
    "purple": "#C084FC",
    "text": "#F1F5F9",
    "text_muted": "#94A3B8",
    "input_bg": "#131622",
}

STYLESHEET = f"""
QWidget {{
    background-color: transparent;
    color: {PALETTE['text']};
    font-family: "Segoe UI", "Tahoma", sans-serif;
    font-size: 10pt;
}}

QMainWindow, QWidget#CentralRoot {{
    background-color: {PALETTE['bg']};
}}

QScrollArea, QScrollArea > QWidget > QWidget {{
    background-color: transparent;
    border: none;
}}

/* Sidebar */
QFrame#Sidebar {{
    background-color: {PALETTE['sidebar']};
    border-right: 1px solid {PALETTE['border']};
}}

QLabel#BrandTitle {{
    color: {PALETTE['text']};
    font-size: 13pt;
    font-weight: 700;
}}

QLabel#BrandSubtitle {{
    color: {PALETTE['cyan']};
    font-size: 8.5pt;
    font-weight: 600;
}}

QPushButton#NavBtn {{
    background-color: transparent;
    color: {PALETTE['text_muted']};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 14px;
    text-align: left;
    font-size: 10pt;
    font-weight: 600;
}}

QPushButton#NavBtn:hover {{
    background-color: {PALETTE['card']};
    color: {PALETTE['text']};
}}

QPushButton#NavBtn[active="true"] {{
    background-color: rgba(99, 102, 241, 0.22);
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['primary']};
}}

/* Cards */
QFrame#Card {{
    background-color: {PALETTE['card']};
    border: 1px solid {PALETTE['border']};
    border-radius: 14px;
}}

QFrame#HeroCard {{
    background-color: qlineargradient(
        x1:0, y1:0, x2:1, y2:1,
        stop:0 #1D2238, stop:1 #161A2C
    );
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 16px;
}}

QLabel#PageTitle {{
    color: {PALETTE['text']};
    font-size: 16pt;
    font-weight: 700;
}}

QLabel#SectionTitle {{
    color: {PALETTE['cyan']};
    font-size: 10.5pt;
    font-weight: 700;
}}

QLabel#Muted {{
    color: {PALETTE['text_muted']};
    font-size: 9pt;
}}

/* Pill badges */
QLabel#BadgeInfo {{
    background-color: rgba(34, 211, 238, 0.14);
    color: {PALETTE['cyan']};
    border: 1px solid rgba(34, 211, 238, 0.38);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 9pt;
    font-weight: 600;
}}

QLabel#BadgeOk {{
    background-color: rgba(52, 211, 153, 0.15);
    color: {PALETTE['emerald']};
    border: 1px solid rgba(52, 211, 153, 0.42);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 9pt;
    font-weight: 700;
}}

QLabel#BadgeWarn {{
    background-color: rgba(245, 158, 11, 0.15);
    color: {PALETTE['amber']};
    border: 1px solid rgba(245, 158, 11, 0.42);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 9pt;
    font-weight: 700;
}}

QLabel#BadgeDanger {{
    background-color: rgba(251, 113, 133, 0.18);
    color: {PALETTE['rose']};
    border: 1px solid rgba(251, 113, 133, 0.55);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 9pt;
    font-weight: 700;
}}

/* Buttons */
QPushButton {{
    background-color: {PALETTE['card_alt']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: #2B324B;
    border-color: {PALETTE['primary_hover']};
}}

QPushButton:pressed {{
    background-color: #1F2538;
}}

QPushButton:disabled {{
    color: #64748B;
    border-color: {PALETTE['border']};
    background-color: #181C29;
}}

QPushButton#PrimaryBtn {{
    background-color: {PALETTE['primary']};
    color: #FFFFFF;
    border: 1px solid {PALETTE['primary_hover']};
    border-radius: 10px;
    padding: 9px 18px;
    font-weight: 700;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: {PALETTE['primary_hover']};
}}

QPushButton#PrimaryBtn:pressed {{
    background-color: {PALETTE['primary_pressed']};
}}

QPushButton#CyanBtn {{
    background-color: rgba(34, 211, 238, 0.18);
    color: {PALETTE['cyan']};
    border: 1px solid {PALETTE['cyan']};
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
}}

QPushButton#CyanBtn:hover {{
    background-color: rgba(34, 211, 238, 0.28);
}}

QPushButton#DangerBtn {{
    background-color: {PALETTE['rose_dark']};
    color: {PALETTE['rose']};
    border: 1px solid {PALETTE['rose']};
    border-radius: 10px;
    padding: 9px 14px;
    font-weight: 700;
}}

QPushButton#DangerBtn:hover {{
    background-color: #63243A;
    color: #FFFFFF;
}}

QPushButton#OkBtn {{
    background-color: rgba(52, 211, 153, 0.2);
    color: {PALETTE['emerald']};
    border: 1px solid {PALETTE['emerald']};
    border-radius: 10px;
    padding: 9px 14px;
    font-weight: 700;
}}

QPushButton#OkBtn:hover {{
    background-color: rgba(52, 211, 153, 0.32);
    color: #FFFFFF;
}}

QPushButton#LinkBtn {{
    background-color: transparent;
    color: {PALETTE['cyan']};
    border: none;
    padding: 4px 2px;
    text-align: left;
    font-weight: 600;
}}

QPushButton#LinkBtn:hover {{
    color: #67E8F9;
}}

/* Inputs */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {PALETTE['input_bg']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {PALETTE['primary']};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {PALETTE['cyan']};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {PALETTE['card']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    selection-background-color: {PALETTE['primary']};
    outline: 0px;
}}

QTextEdit, QPlainTextEdit {{
    background-color: {PALETTE['input_bg']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
    padding: 8px;
    selection-background-color: {PALETTE['primary']};
}}

/* Tree / Table */
QTreeWidget, QListWidget, QTableWidget {{
    background-color: {PALETTE['input_bg']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
    alternate-background-color: #171B2A;
    gridline-color: {PALETTE['border']};
}}

QTreeWidget::item, QListWidget::item {{
    padding: 4px 6px;
}}

QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected {{
    background-color: rgba(99, 102, 241, 0.35);
    color: #FFFFFF;
}}

QHeaderView::section {{
    background-color: {PALETTE['card_alt']};
    color: {PALETTE['cyan']};
    border: none;
    border-bottom: 1px solid {PALETTE['border_strong']};
    padding: 6px 8px;
    font-weight: 700;
}}

/* CheckBox */
QCheckBox {{
    color: {PALETTE['text']};
    spacing: 8px;
}}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid {PALETTE['border_strong']};
    background-color: {PALETTE['input_bg']};
}}

QCheckBox::indicator:checked {{
    background-color: {PALETTE['primary']};
    border-color: {PALETTE['primary_hover']};
}}

/* Progress bar */
QProgressBar {{
    background-color: {PALETTE['input_bg']};
    border: 1px solid {PALETTE['border']};
    border-radius: 5px;
    height: 8px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {PALETTE['primary']}, stop:1 {PALETTE['cyan']});
    border-radius: 4px;
}}

/* Status bar */
QFrame#StatusBar {{
    background-color: {PALETTE['sidebar']};
    border-top: 1px solid {PALETTE['border']};
}}

/* Scrollbars */
QScrollBar:vertical {{
    background-color: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background-color: {PALETTE['border_strong']};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {PALETTE['primary']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background-color: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background-color: {PALETTE['border_strong']};
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""
