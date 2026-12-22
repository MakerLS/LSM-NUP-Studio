"""Tema visual (QSS): Matrix (por defecto), oscuro y claro."""
from __future__ import annotations

# Rojo y gualda 🇪🇸 (temas oscuro y claro)
ACCENT = "#c60b1e"      # rojo de la bandera
ACCENT_2 = "#e0620d"    # rojo -> naranja (los degradados con texto blanco terminan aquí: se lee bien)
GOLD = "#f1bf00"        # gualda

DARK = dict(bg="#0f1117", panel="#161a23", panel2="#1d2230", border="#2a3142",
            text="#e8ebf2", muted="#8b93a7", hover="#232a3a", sel="#3a1d1f")
LIGHT = dict(bg="#f4f5f9", panel="#ffffff", panel2="#eef0f6", border="#d9dce6",
             text="#1b1f2a", muted="#6b7385", hover="#e9ebf3", sel="#fff0c2")
# Matrix: verde fósforo sobre casi negro, esquinas rectas y letra monoespaciada
MATRIX = dict(bg="#010803", panel="#041208", panel2="#071c0d", border="#0f4a22",
              text="#5cff86", muted="#2aa04d", hover="#0a2a13", sel="#0c3a19")
M_ACCENT, M_ACCENT_2, M_LIME = "#0f9e3c", "#39ff6a", "#b8ff3c"

THEMES = ("matrix", "dark", "light")
DEFAULT_THEME = "matrix"

# El tema en uso (lo cambia apply(); lo leen los que pintan a mano: casillas de formato, desplegables…)
_current = DEFAULT_THEME


def current() -> str:
    return _current


def gold() -> str:
    """El color «destacado» del tema (gualda; lima en Matrix)."""
    return M_LIME if _current == "matrix" else GOLD


def format_colors() -> dict[str, str] | None:
    """Los colores de las columnas de la SD en Matrix (los NUP en un tono, cada carpeta en el suyo); None: los de
    siempre."""
    if _current != "matrix":
        return None
    out = {k: M_LIME for k in ("nup_raw", "nup_zmin", "nup_zmed", "nup_zmax", "nup_lz4b")}
    out.update({"dir_nl": "#7ad6ff", "dir_nx2": "#2be8c8", "dir_raw": "#d8e8d8"})
    return out


def _check_icon() -> str:
    """El ✓ oscuro de las casillas marcadas (Matrix), como ruta para la hoja de estilo."""
    import os
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets",
                        "check_dark.svg").replace("\\", "/")


def tint(color: str, c: dict, alpha: float = 0.13) -> str:
    """Mezcla el color con el fondo del panel (QSS no admite rgba en todos los sitios)."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c["panel"][i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * alpha + y * (1 - alpha)):02x}" for x, y in zip(a, b))


def _spec(mode: str, accent: str) -> dict:
    if mode == "matrix":
        return dict(c=MATRIX, accent=M_ACCENT, accent2=M_ACCENT_2, gold=M_LIME, gold2="#8fd62a", gold_hover="#d4ff7a",
                    on_accent="#010803", on_gold="#010803", brand=M_ACCENT_2,
                    red_title=M_LIME, gold_title=M_LIME, orange_title=M_ACCENT_2,
                    font='"Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace', r=0, sidebar="transparent")
    if mode == "light":
        return dict(c=LIGHT, accent=accent, accent2=ACCENT_2, gold=GOLD, gold2="#e0a000", gold_hover="#ffd23a",
                    on_accent="white", on_gold="#2a1d00", brand=accent,
                    red_title=accent, gold_title="#a67c00", orange_title=ACCENT_2,
                    font='"Segoe UI Variable", "Segoe UI", "Inter", sans-serif', r=1, sidebar=LIGHT["panel"])
    return dict(c=DARK, accent=accent, accent2=ACCENT_2, gold=GOLD, gold2="#e0a000", gold_hover="#ffd23a",
                on_accent="white", on_gold="#2a1d00", brand=GOLD,
                red_title="#ff5a5f", gold_title=GOLD, orange_title="#ff8a3d",
                font='"Segoe UI Variable", "Segoe UI", "Inter", sans-serif', r=1, sidebar=DARK["panel"])


def qss(mode: str = DEFAULT_THEME, accent: str = ACCENT) -> str:
    s = _spec(mode if mode in THEMES else DEFAULT_THEME, accent)
    c, A, A2, G = s["c"], s["accent"], s["accent2"], s["gold"]
    R = lambda px: f"{px * s['r']}px"      # noqa: E731  (en Matrix, esquinas rectas)
    mx = mode == "matrix"
    extra = ""
    if mx:
        extra = f"""
QLabel#h1 {{ letter-spacing: 2px; }}
QPushButton#nav:checked {{ background: {A2}; color: {s['on_accent']}; border-left: 4px solid {G}; }}
QPushButton#primary, QPushButton#gold {{ letter-spacing: 1px; }}
QPushButton#primary {{ background: {A}; color: {s['on_accent']}; }}
QPushButton#primary:hover {{ background: {A2}; }}
QPushButton:hover {{ border-color: {A2}; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border: 2px solid {c['muted']}; background: {c['bg']}; }}
QCheckBox::indicator:hover {{ border-color: {A2}; }}
QCheckBox::indicator:checked {{ background: {A2}; border-color: {A2}; image: url("{_check_icon()}"); }}
QCheckBox::indicator:disabled {{ border-color: {c['border']}; background: {c['panel']}; }}
QCheckBox:checked {{ color: {A2}; }}
QProgressBar {{ height: 14px; }}
QProgressBar::chunk {{ background: {A2}; width: 9px; margin: 1px; }}
"""
    return f"""
* {{ font-family: {s['font']}; font-size: 10pt; }}
QMainWindow, QDialog, QMessageBox, QWidget#root {{ background: {c['bg']}; color: {c['text']}; }}
QWidget {{ color: {c['text']}; }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel[muted="true"] {{ color: {c['muted']}; }}
QLabel#h1 {{ font-size: 17pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#brand {{ font-size: 15pt; font-weight: 700; padding: 0px 2px; color: {s['brand']}; }}

/* --- barra lateral: un recuadro por apartado --- */
QFrame#sidebar {{ background: {s['sidebar']}; border-right: 1px solid {c['border']}; }}
QFrame#navbox {{ background: {c['panel'] if mx else c['panel2']}; border: 1px solid {c['border']}; border-radius: {R(12)}; }}
QPushButton#nav {{
    text-align: left; padding: 8px 10px; border: none; border-radius: {R(8)};
    background: transparent; color: {c['muted']}; font-size: 10.5pt;
}}
QPushButton#nav:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#nav:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {A}, stop:1 {A2});
    color: {s['on_accent']}; font-weight: 600; border-left: 4px solid {G};
}}
QPushButton#nav:disabled {{ color: {c['border']}; }}
QLabel#navhead {{ color: {G if mx else A}; font-size: 8pt; font-weight: 700; letter-spacing: 1.5px;
    padding: 2px 4px 5px 4px; border-bottom: 1px solid {c['border']}; }}
QLabel#navsoon {{ color: {c['border']}; font-size: 9pt; font-style: italic; padding: 2px 14px 4px 14px; }}
QFrame#navsep {{ background: {A}; border: none; }}

/* --- tarjetas --- */
QFrame#card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: {R(14)}; }}
QFrame#card[tone="red"] {{ border-top: 3px solid {A};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tint(A, c)}, stop:0.45 {c['panel']}); }}
QFrame#card[tone="gold"] {{ border-top: 3px solid {G};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tint(G, c)}, stop:0.45 {c['panel']}); }}
QFrame#card[tone="orange"] {{ border-top: 3px solid {A2};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tint(A2, c)}, stop:0.45 {c['panel']}); }}
QFrame#card[tone="red"] QLabel#h2 {{ color: {s['red_title']}; }}
QFrame#card[tone="gold"] QLabel#h2 {{ color: {s['gold_title']}; }}
QFrame#card[tone="orange"] QLabel#h2 {{ color: {s['orange_title']}; }}
QFrame#card[tone] QTreeWidget, QFrame#card[tone] QTableWidget {{ background: transparent; }}
QFrame#card[tone] QHeaderView, QFrame#card[tone] QHeaderView::section {{ background: transparent; }}
QFrame#drop {{ background: {c['panel']}; border: 2px dashed {c['border']}; border-radius: {R(16)}; }}
QFrame#drop[hot="true"] {{ border-color: {G}; background: {c['sel']}; }}
QFrame#pill {{ background: {c['panel2']}; border-radius: {R(8)}; }}

/* --- controles --- */
QPushButton {{
    background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: {R(9)};
    padding: 6px 12px;
}}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:disabled {{ color: {c['muted']}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {A}, stop:1 {A2});
    color: {s['on_accent']}; border: none; font-weight: 600; padding: 9px 18px;
}}
QPushButton#primary:disabled {{ background: {c['border']}; color: {c['muted']}; }}
QPushButton#gold {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {G}, stop:1 {s['gold2']});
    color: {s['on_gold']}; border: none; font-weight: 700; padding: 8px 16px;
}}
QPushButton#gold:hover {{ background: {s['gold_hover']}; }}
QPushButton#gold:disabled {{ background: {c['border']}; color: {c['muted']}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {c['muted']}; padding: 2px 6px; }}
QPushButton#ghost:hover {{ color: {c['text']}; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: {R(8)};
    padding: 5px 8px; selection-background-color: {A};
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {G}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
    selection-background-color: {c['sel']}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: {R(4)}; border: 1px solid {c['border']};
    background: {c['panel2']}; }}
QCheckBox::indicator:checked {{ background: {A}; border-color: {A}; }}

QTreeWidget, QTableWidget, QListWidget {{
    background: {c['panel']}; border: 1px solid {c['border']}; border-radius: {R(12)};
    alternate-background-color: {c['panel2']}; outline: none;
}}
QTreeWidget::item, QTableWidget::item {{ padding: 3px 2px; }}
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
    background: {c['sel']}; color: {c['text']}; }}
QHeaderView {{ background: {c['panel']}; border: none; }}
QTableCornerButton::section {{ background: {c['panel']}; border: none; }}
QHeaderView::section {{ background: {c['panel']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 6px; font-weight: 600; }}

QProgressBar {{ background: {c['panel2']}; border: none; border-radius: {R(6)}; height: 12px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: {R(6)};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {A}, stop:0.5 {A2}, stop:1 {G}); }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: {R(4)}; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: {R(4)}; min-width: 30px; }}
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px; }}
QSplitter::handle {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollArea#framed {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: {R(12)}; }}
QTabWidget::pane {{ border: none; }}
{extra}"""


def set_current(mode: str) -> None:
    global _current
    _current = mode if mode in THEMES else DEFAULT_THEME


def apply(app, mode: str) -> None:
    """Pone el tema en la aplicación y lo recuerda (para lo que se pinta a mano)."""
    global _current
    _current = mode if mode in THEMES else DEFAULT_THEME
    app.setStyleSheet(qss(_current))
