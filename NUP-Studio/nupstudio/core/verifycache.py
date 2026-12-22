"""Verificación obligatoria: nada se hace con un NUP hasta que se ha comprobado entero (estructura,
TOC y SHA-256 de cada archivo). El programa verifica CADA VEZ (cache_dir=None): no recuerda resultados
de una vez para otra. Con cache_dir, el resultado se guardaría en cache/verificados.json por ruta, tamaño
y fecha de cada parte (se conserva para usos internos y tests).
"""
from __future__ import annotations

import datetime
import json
import os

from ..i18n import N_, tr
from .ops import verify
from .parts import find_parts
from .reader import NupReader
from .writer import phased

NAME = "verificados.json"


def _key(parts: list[str]) -> str:
    items = []
    for p in parts:
        st = os.stat(p)
        items.append(f"{os.path.normcase(os.path.abspath(p))}|{st.st_size}|{st.st_mtime_ns}")
    return "\n".join(items)


def _load(cache_dir: str) -> dict:
    try:
        with open(os.path.join(cache_dir, NAME), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def is_verified(cache_dir: str | None, path: str) -> str | None:
    """Fecha de la verificación correcta si el NUP (todas sus partes) no ha cambiado desde entonces."""
    if not cache_dir:
        return None
    try:
        return _load(cache_dir).get(_key(find_parts(path)))
    except OSError:
        return None


def mark_verified(cache_dir: str | None, path: str) -> None:
    if not cache_dir:
        return
    os.makedirs(cache_dir, exist_ok=True)
    data = _load(cache_dir)
    data[_key(find_parts(path))] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    # (solo se guardan entradas de archivos que siguen existiendo)
    data = {k: v for k, v in data.items() if all(os.path.exists(x.split("|")[0]) for x in k.split("\n"))}
    tmp = os.path.join(cache_dir, NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=0)
    os.replace(tmp, os.path.join(cache_dir, NAME))


class VerifyError(ValueError):
    pass


def ensure_verified(path: str, cache_dir: str | None, progress=None, cancelled=None,
                    phase: str = N_("Verificando NUP")) -> None:
    """Si no consta como verificado, lo verifica entero; si hay problemas, VerifyError (no se sigue)."""
    if is_verified(cache_dir, path):
        return
    with NupReader(path) as r:
        problems = verify(r, True, phased(progress, tr(phase)), cancelled)
    if problems:
        raise VerifyError(tr("El NUP no ha pasado la verificación: no se hace nada con él.") + "\n\n"
                          + "\n".join(problems[:20]) + ("\n…" if len(problems) > 20 else ""))
    mark_verified(cache_dir, path)
