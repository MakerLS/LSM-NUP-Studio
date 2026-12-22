"""Metadatos editados (título, editor, versión, icono, Build ID): se aplican a todo lo que se genera,
sin tocar los originales. Junto a base/ en la carpeta extraída quedan icon.jpg (el editado, 256×256)
y control.nacp (si el NUP/dump lo traía).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from .reader import NupReader
from ..i18n import tr


@dataclass
class AppMeta:
    """Lo que el usuario edita (vale para Empaquetar y Desempaquetar)."""
    title: str | None = None
    publisher: str | None = None
    display_version: str | None = None
    icon: bytes | None = None
    nacp: bytes | None = None
    titles: dict[str, str] = field(default_factory=dict)
    build_id: bytes | None = None    # None = el del dump (exefs/main); si no, el editado (32 bytes)


def parse_build_id(text: str) -> bytes | None:
    """Texto hex (con o sin espacios, hasta 64 cifras) -> 32 bytes con ceros al final. Vacío -> None."""
    t = "".join(text.split()).upper()
    if not t:
        return None
    if len(t) > 64 or len(t) % 2 or any(c not in "0123456789ABCDEF" for c in t):
        raise ValueError(tr("Build ID: hasta 64 cifras hexadecimales (32 bytes), en número par."))
    return bytes.fromhex(t).ljust(32, b"\0")


def build_id_text(bid: bytes | None) -> str:
    """32 bytes -> hex sin los ceros de relleno del final (como lo muestran las herramientas)."""
    return bid.rstrip(b"\0").hex().upper() if bid else ""


def sidecar_files(app: AppMeta) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    if app.icon:
        out["icon.jpg"] = app.icon
    if app.nacp:
        out["control.nacp"] = app.nacp
    # (sin nupstudio.json: no se reempaqueta; título/versión ya van en el nombre de la carpeta)
    return out


def write_sidecars(folder: str, app: AppMeta) -> None:
    for name, data in sidecar_files(app).items():
        p = os.path.join(folder, name)
        if os.path.exists(p):
            os.remove(p)          # por si es un enlace duro: no escribir «a través» de él
        with open(p, "wb") as fh:
            fh.write(data)


def app_meta_from_nup(r: NupReader) -> AppMeta:
    _pkg, m = r.app_meta()
    return AppMeta(m.title, m.publisher, m.display_version, m.icon, m.nacp, dict(m.titles))


# --- NUP con metadatos nuevos (copia; el original no se toca) ---------------------------
