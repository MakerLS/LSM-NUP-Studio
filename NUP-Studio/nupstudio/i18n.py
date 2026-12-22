"""Idioma de la interfaz: español (original), inglés, francés, alemán, italiano y portugués.

Los textos se escriben en español en el código y se traducen con ``tr()``:

    tr("Abrir NUP")                          -> "Open NUP" en inglés
    tr("{n} archivos", n=12)                 -> "12 files"

El español es la clave: si falta una traducción, se ve el texto en español (nunca un hueco).
Los catálogos son JSON en ``nupstudio/assets/locales/<código>.json`` ({"texto español": "traducción"}).

Textos que se definen a nivel de módulo (antes de saber el idioma) se marcan con ``N_()``,
que no traduce nada: solo sirve para que el test de catálogos los encuentre. Se traducen al usarlos,
con ``tr(CONSTANTE)``.
"""
from __future__ import annotations

import json
import os

LANGS: dict[str, str] = {           # código -> nombre en su propio idioma (así se ve en el selector)
    "es": "Español",
    "en": "English",
    "fr": "Français",
    "de": "Deutsch",
    "it": "Italiano",
    "pt": "Português",
}
DEFAULT = "es"
LOCALES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "locales")

_lang = DEFAULT
_catalog: dict[str, str] = {}
_dirs: list[str] = [LOCALES_DIR]      # un paquete con sus propios textos añade aquí su carpeta locales/


def _read(folder: str, code: str) -> dict[str, str]:
    try:
        with open(os.path.join(folder, f"{code}.json"), encoding="utf-8") as fh:
            return {k: v for k, v in json.load(fh).items() if v}
    except (OSError, ValueError):
        return {}


def load_catalog(code: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if code != DEFAULT:
        for d in _dirs:
            out.update(_read(d, code))
    return out


def add_catalog_dir(folder: str) -> None:
    """Suma los catálogos de un paquete (carpeta con <código>.json), también al idioma ya activo."""
    if folder not in _dirs:
        _dirs.append(folder)
        if _lang != DEFAULT:
            _catalog.update(_read(folder, _lang))


def set_language(code: str | None) -> str:
    """Fija el idioma (código de LANGS; otro valor -> español). Devuelve el código aplicado."""
    global _lang, _catalog
    code = (code or DEFAULT).lower()[:2]
    if code not in LANGS:
        code = DEFAULT
    _lang, _catalog = code, load_catalog(code)
    return code


def language() -> str:
    return _lang


def system_language() -> str:
    """Idioma de Windows si es uno de los seis; si no, inglés."""
    try:
        from PySide6.QtCore import QLocale
        code = QLocale.system().name()[:2].lower()
    except Exception:  # noqa: BLE001
        code = ""
    return code if code in LANGS else "en"


def tr(text: str, **kw) -> str:
    s = _catalog.get(text, text)
    if kw:
        try:
            return s.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text.format(**kw)            # traducción con marcadores rotos: mejor el original
    return s


def N_(text: str) -> str:
    """Marca un texto para traducir más tarde (con tr), sin traducirlo ahora."""
    return text
