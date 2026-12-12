"""Tema visual (QSS). Oscuro por defecto, con acento configurable."""
from __future__ import annotations

# Rojo y gualda 🇪🇸
ACCENT = "#c60b1e"      # rojo de la bandera
ACCENT_2 = "#e0620d"    # rojo -> naranja (los degradados con texto blanco terminan aquí: se lee bien)
GOLD = "#f1bf00"        # gualda

DARK = dict(bg="#0f1117", panel="#161a23", panel2="#1d2230", border="#2a3142",
            text="#e8ebf2", muted="#8b93a7", hover="#232a3a", sel="#3a1d1f")
LIGHT = dict(bg="#f4f5f9", panel="#ffffff", panel2="#eef0f6", border="#d9dce6",
             text="#1b1f2a", muted="#6b7385", hover="#e9ebf3", sel="#fff0c2")


def tint(color: str, c: dict, alpha: float = 0.13) -> str:
    """Mezcla el color con el fondo del panel (QSS no admite rgba en todos los sitios)."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c["panel"][i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * alpha + y * (1 - alpha)):02x}" for x, y in zip(a, b))


def qss(mode: str = "dark", accent: str = ACCENT) -> str:
    c = DARK if mode == "dark" else LIGHT
    return f"""
* {{ font-family: "Segoe UI Variable", "Segoe UI", "Inter", sans-serif; font-size: 10pt; }}
QMainWindow, QDialog, QMessageBox, QWidget#root {{ background: {c['bg']}; color: {c['text']}; }}
QWidget {{ color: {c['text']}; }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel[muted="true"] {{ color: {c['muted']}; }}
QLabel#h1 {{ font-size: 17pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#brand {{ font-size: 14pt; font-weight: 700; padding: 6px 4px; color: {GOLD if mode == "dark" else accent}; }}

/* --- barra lateral --- */
QFrame#sidebar {{ background: {c['panel']}; border-right: 1px solid {c['border']}; }}
QPushButton#nav {{
    text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
    background: transparent; color: {c['muted']}; font-size: 10.5pt;
}}
QPushButton#nav:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#nav:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {ACCENT_2});
    color: white; font-weight: 600; border-left: 4px solid {GOLD};
}}
QPushButton#nav:disabled {{ color: {c['border']}; }}

/* --- tarjetas --- */
QFrame#card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 14px; }}
QFrame#card[tone="red"] {{ border-top: 3px solid {accent};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tint(accent, c)}, stop:0.45 {c['panel']}); }}
QFrame#card[tone="gold"] {{ border-top: 3px solid {GOLD};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tint(GOLD, c)}, stop:0.45 {c['panel']}); }}
QFrame#card[tone="orange"] {{ border-top: 3px solid {ACCENT_2};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tint(ACCENT_2, c)}, stop:0.45 {c['panel']}); }}
QFrame#card[tone="red"] QLabel#h2 {{ color: {accent if mode == "light" else "#ff5a5f"}; }}
QFrame#card[tone="gold"] QLabel#h2 {{ color: {GOLD if mode == "dark" else "#a67c00"}; }}
QFrame#card[tone="orange"] QLabel#h2 {{ color: {ACCENT_2 if mode == "light" else "#ff8a3d"}; }}
QFrame#card[tone] QTreeWidget, QFrame#card[tone] QTableWidget {{ background: transparent; }}
QFrame#card[tone] QHeaderView, QFrame#card[tone] QHeaderView::section {{ background: transparent; }}
QFrame#drop {{ background: {c['panel']}; border: 2px dashed {c['border']}; border-radius: 16px; }}
QFrame#drop[hot="true"] {{ border-color: {GOLD}; background: {c['sel']}; }}
QFrame#pill {{ background: {c['panel2']}; border-radius: 8px; }}

/* --- controles --- */
QPushButton {{
    background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 9px;
    padding: 6px 12px;
}}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:disabled {{ color: {c['muted']}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {ACCENT_2});
    color: white; border: none; font-weight: 600; padding: 9px 18px;
}}
QPushButton#primary:disabled {{ background: {c['border']}; color: {c['muted']}; }}
QPushButton#gold {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {GOLD}, stop:1 #e0a000);
    color: #2a1d00; border: none; font-weight: 700; padding: 8px 16px;
}}
QPushButton#gold:hover {{ background: #ffd23a; }}
QPushButton#gold:disabled {{ background: {c['border']}; color: {c['muted']}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {c['muted']}; padding: 2px 6px; }}
QPushButton#ghost:hover {{ color: {c['text']}; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 8px;
    padding: 5px 8px; selection-background-color: {accent};
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {GOLD}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
    selection-background-color: {c['sel']}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {c['border']};
    background: {c['panel2']}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; }}

QTreeWidget, QTableWidget, QListWidget {{
    background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px;
    alternate-background-color: {c['panel2']}; outline: none;
}}
QTreeWidget::item, QTableWidget::item {{ padding: 3px 2px; }}
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
    background: {c['sel']}; color: {c['text']}; }}
QHeaderView {{ background: {c['panel']}; border: none; }}
QTableCornerButton::section {{ background: {c['panel']}; border: none; }}
QHeaderView::section {{ background: {c['panel']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 6px; font-weight: 600; }}

QProgressBar {{ background: {c['panel2']}; border: none; border-radius: 6px; height: 12px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:0.5 {ACCENT_2}, stop:1 {GOLD}); }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 4px; min-width: 30px; }}
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px; }}
QSplitter::handle {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollArea#framed {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QTabWidget::pane {{ border: none; }}
"""


