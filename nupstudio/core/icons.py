"""Iconos: normalizar a 256×256 JPEG (lo que espera la consola), buscar en dumps
y exportar a los sitios donde los leen los loaders."""
from __future__ import annotations

import io
import os

from ..i18n import tr

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None

ICON_SIZE = 256
# nombres que dejan las herramientas de volcado / los usuarios junto al dump
ICON_CANDIDATES = [
    "icon.jpg", "icon.jpeg", "icon.png", "icon.webp",
    "icon_AmericanEnglish.dat", "icon_BritishEnglish.dat", "icon_Japanese.dat",
    "cover.jpg", "cover.png",
]


def sniff(data: bytes) -> str | None:
    if data[:2] == b"\xff\xd8":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def normalize_icon(data: bytes, quality: int = 92, crop: bool = True) -> bytes:
    """Cualquier imagen -> JPEG 256×256 RGB (recorte centrado o con bandas)."""
    if Image is None:
        if sniff(data) == "jpeg":
            return data
        raise RuntimeError(tr("Instala Pillow para convertir iconos"))
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (0, 0, 0))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    if crop:
        im = ImageOps.fit(im, (ICON_SIZE, ICON_SIZE), Image.LANCZOS)
    else:
        im = ImageOps.pad(im, (ICON_SIZE, ICON_SIZE), Image.LANCZOS, color=(0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def find_icon(folder: str) -> str | None:
    """Busca un icono en la raíz del dump o en base/."""
    for sub in ("", "base", "control", "base/control"):
        d = os.path.join(folder, sub)
        if not os.path.isdir(d):
            continue
        lower = {n.lower(): n for n in os.listdir(d)}
        for cand in ICON_CANDIDATES:
            if cand.lower() in lower:
                p = os.path.join(d, lower[cand.lower()])
                try:
                    with open(p, "rb") as fh:
                        if sniff(fh.read(16)):
                            return p
                except OSError:
                    pass
    return None


def find_nacp(folder: str) -> str | None:
    for sub in ("", "base", "control", "base/control"):
        p = os.path.join(folder, sub, "control.nacp")
        if os.path.isfile(p):
            return p
    return None
