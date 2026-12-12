"""Convenciones de nombre: editor por defecto, versión visible y nombre del .nup."""
from __future__ import annotations

import re

from . import format as F

_BAD = re.compile(r'[<>"/\\|?*\x00-\x1f]')


DEFAULT_PUBLISHER = "LSM NUP Studio"


def default_publisher() -> str:
    """Editor por defecto: «LSM NUP Studio» (se fuerza al cargar; editable en la interfaz)."""
    return DEFAULT_PUBLISHER


def auto_version(pkgs) -> str:
    """v0 si solo hay base; v<nº de la update más alta> si hay updates; + « + DLCs» si hay DLC.

    `pkgs`: objetos con .kind y .version (DumpPackage, PackageInput o Package.rec).
    """
    ups = [p.version for p in pkgs if p.kind == F.Kind.UPDATE]
    v = f"v{max(ups) if ups else 0}"
    if any(p.kind == F.Kind.ADDON for p in pkgs):
        v += " + DLCs"
    return v


def safe_filename(name: str) -> str:
    """Válido en Windows: «:» -> « -», fuera <>"/\\|?*, sin puntos/espacios finales."""
    name = name.replace(":", " -")
    name = _BAD.sub("", name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ")
    return name or "juego"


CODEC_TAGS = {"raw": "RAW", "spec": "ZSTD", "lz4b": "LZ4B"}
_TAG_RX = re.compile(r"\s*\[(RAW|ZSTD|LZ4B)\]$", re.I)


def codec_tag(policy_key: str) -> str:
    return CODEC_TAGS.get(policy_key, policy_key.upper())


def nup_filename(title: str, version: str, policy_key: str = "") -> str:
    """«Mario Kart World [v65536 + DLCs] [RAW].nup»"""
    name = safe_filename(title)
    if version:
        name += f" [{version}]"
    if policy_key:
        name += f" [{codec_tag(policy_key)}]"
    return name + ".nup"


def tag_from_counts(counts: dict) -> str:
    """Etiqueta según lo que REALMENTE contiene el NUP: algo LZ4B -> LZ4B; si no, algo Zstd -> ZSTD;
    si no, RAW. (counts: códec -> nº de archivos, como WriteResult.counts)"""
    if counts.get(2):
        return "lz4b"
    if counts.get(1):
        return "spec"
    return "raw"


def finalize_name(result) -> None:
    """Tras escribir: renombra «… [X].nup» a la etiqueta real del contenido (si cambia)."""
    import os
    real = retag(result.path, tag_from_counts(result.counts))
    if real != result.path and not os.path.exists(real):
        os.replace(result.path, real)
        result.path = real


def retag(path: str, policy_key: str) -> str:
    """Cambia (o añade) la etiqueta de compresión final: «… [ZSTD].nup» -> «… [RAW].nup»."""
    import os
    folder, name = os.path.split(path)
    stem = name.split(".nup")[0]
    stem = _TAG_RX.sub("", stem)
    return os.path.join(folder, f"{stem} [{codec_tag(policy_key)}].nup")
