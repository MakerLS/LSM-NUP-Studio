"""Pestaña «Créditos»: los proyectos de GitHub (y demás) de los que sale lo que sabe LSM NUP Studio."""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ... import __version__
from ...i18n import N_, tr
from ..widgets import card, muted

# (proyecto, autor, enlace, licencia, qué hemos tomado de él)
PROJECTS = [
    ("nup", "a55uka", "https://github.com/a55uka/nup", "MIT",
     N_("La especificación del formato NUP v1 (SPEC.md) y su herramienta de referencia: el formato que este "
        "programa lee y escribe, la estructura base/ · updates/<versión>/ · dlc/<id>/ y el Zstd de nivel 3 "
        "de «nup pack».")),
    ("nx2-flow", "Olmectron", "https://github.com/Olmectron/nx2-flow", "GPL-2.0-or-later · MIT",
     N_("El códec 2 LZ4B con los mismos parámetros que su script nup_compress_lz4b.py, y el formato de la carpeta "
        "para LayeredFS de su menú (extract.cpp): romfs.bin, módulos .stub, info.txt, nombre de la carpeta y "
        "romfs.bin/ en partes para FAT32.")),
    ("N Launcher", "davidkalil10", "https://github.com/davidkalil10/n-launcher", "MIT",
     N_("Cómo carga los NUP en la consola: por qué RAW es lo mejor (copia a la SD los RomFS comprimidos de más "
        "de 64 MiB), el NUP partido como carpeta «….nup» con 00, 01… para FAT32 y su lista de juegos probados.")),
    ("NX2 BreRun", "byizmysh", "https://github.com/byizmysh/nx2-brerun", "GPL-2.0",
     N_("Los nombres de NUP partidos que se reconocen (.001, .part1, .aa, .nu0, carpeta con 00, 01…) y el "
        "tamaño de parte de 4000 MiB para FAT32.")),
    ("nup tool", "TheGreatAion", "https://github.com/TheGreatAion/nup-tool", "MIT",
     N_("La idea de avisar cuando un ejecutable de exefs es más corto de lo que dice su cabecera (copia por FTP "
        "en modo texto) y de mostrar los paquetes encontrados antes de empaquetar.")),
    ("NUP Extractor", "SPIN0ZAi", "https://github.com/SPIN0ZAi/nup-extractor", "MIT",
     N_("Ideas de interfaz: inspeccionar y verificar el NUP antes de extraer y el Title ID y el Build ID con "
        "botón de copiar.")),
    ("NUPPacker", "PastaLaPate", "https://github.com/PastaLaPate/NUPPacker", "AGPL-3.0",
     N_("La detección automática de la estructura del dump (base/, updates/<versión>/, dlc/<titleid>/) al elegir "
        "la carpeta.")),
]

def _link(url: str, text: str | None = None) -> str:
    return f'<a href="{url}" style="color:#f1bf00; text-decoration:none;">{text or url}</a>'


def _label(html: str, wrap: bool = True) -> QLabel:
    lb = QLabel(html)
    lb.setTextFormat(Qt.RichText)
    lb.setOpenExternalLinks(True)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextBrowserInteraction)
    return lb


class CreditsPage(QWidget):
    def __init__(self, jobs, settings):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        t = QLabel(tr("Créditos"))
        t.setObjectName("h1")
        root.addWidget(t)
        root.addWidget(muted(tr("LSM NUP Studio {version} existe gracias al trabajo publicado por estas personas. "
                                "Gracias a todas ellas por compartirlo.", version=__version__)))

        body = QWidget()
        # 8 celdas iguales (4 filas × 2 columnas): los 7 proyectos y la nota final
        g = QGridLayout(body)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(12)
        tones = ("gold", "red", "orange")
        for i, (name, author, url, lic, what) in enumerate(PROJECTS):
            lay = QVBoxLayout()
            lay.setContentsMargins(14, 12, 14, 12)
            lay.setSpacing(4)
            h = _label(f"<b style='font-size:13pt'>{name}</b>  ·  {author}", wrap=False)
            lay.addWidget(h)
            lay.addWidget(_label(_link(url) + f"  ·  <span style='color:#8a8f98'>{lic}</span>", wrap=False))
            lay.addWidget(_label(escape(tr(what))))
            lay.addStretch()
            g.addWidget(card(lay, tone=tones[i % 3]), i // 2, i % 2)
        i = len(PROJECTS)
        lay = QVBoxLayout()
        lay.setContentsMargins(14, 12, 14, 12)
        lay.addStretch()
        note = _label(escape(tr("Cada proyecto conserva su propia licencia. LSM NUP Studio no incluye claves, firmware "
                                "ni contenido de Nintendo: solo trabaja con dumps propios y sin cifrar.")))
        note.setAlignment(Qt.AlignCenter)
        note.setStyleSheet("color:#8a8f98;")
        lay.addWidget(note)
        lay.addStretch()
        g.addWidget(card(lay, tone=tones[i % 3]), i // 2, i % 2)
        for c in range(2):
            g.setColumnStretch(c, 1)
        for r in range((i + 2) // 2):
            g.setRowStretch(r, 1)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setWidget(body)
        sc.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        root.addWidget(sc, 1)
