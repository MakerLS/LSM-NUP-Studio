"""Las máscaras (marcos) que se ponen encima de las imágenes de los juegos de Switch 1, en la carpeta MASCARAS
junto al programa, para poder cambiarlas sin tocar el programa:

    MASCARAS\\icono_switch1.png    el marco del icono (256×256, con transparencia)
    MASCARAS\\banner_switch1.png   el marco del banner de la publicación (solo en la edición que publica)

Si falta una, se pone la de fábrica (la que va dentro del programa) la primera vez que hace falta; si no se puede
escribir ahí, se usa la de fábrica directamente.
"""
from __future__ import annotations

import os
import shutil
import sys

MASKS_DIR = "MASCARAS"
ICON_MASK = "icono_switch1.png"
BANNER_MASK = "banner_switch1.png"
ICON_DEFAULT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets",
                            "marco_s1_icon.png")


def program_dir() -> str:
    """La carpeta del programa: la del .exe (compilado) o la que contiene el paquete nupstudio/ (desarrollo)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def mask_path(name: str, default: str, site: str | None = None) -> str:
    """La máscara de MASCARAS (y, si no está, la de fábrica, que se deja ahí para que se vea qué cambiar)."""
    d = os.environ.get("NUPSTUDIO_MASKS_DIR") or os.path.join(site or program_dir(), MASKS_DIR)
    p = os.path.join(d, name)
    if os.path.isfile(p):
        return p
    if os.path.isfile(default):
        try:
            os.makedirs(d, exist_ok=True)
            shutil.copyfile(default, p)
            return p
        except OSError:
            return default
    return p


def ensure(site: str | None = None) -> None:
    """Al abrir el programa: MASCARAS con la del icono (la del banner la pone la parte que publica)."""
    mask_path(ICON_MASK, ICON_DEFAULT, site)
