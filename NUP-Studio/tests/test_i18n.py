"""Catálogos de idioma: completos y con los mismos marcadores {x} que el texto original."""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from i18n_keys import catalogs  # noqa: E402

from nupstudio import i18n  # noqa: E402


def _cat(folder, code):
    with open(os.path.join(folder, f"{code}.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_catalogs_complete_and_placeholders():
    ph = lambda s: sorted(re.findall(r"\{[a-z_]*\}", s))  # noqa: E731
    for folder, ks in catalogs().items():
        for code in i18n.LANGS:
            if code == i18n.DEFAULT:
                continue
            cat = _cat(folder, code)
            missing = [k for k in ks if not cat.get(k)]
            assert not missing, (folder, code, missing[:5])
            for k in ks:
                assert ph(k) == ph(cat[k]), (folder, code, k)


def test_tr_switches_and_falls_back():
    try:
        assert i18n.set_language("en") == "en"
        assert i18n.tr("Extraer") == "Extract"
        assert i18n.tr("{n} archivos", n=3) == "3 files"
        assert i18n.tr("texto que no existe") == "texto que no existe"
        assert i18n.set_language("xx") == "es"
        assert i18n.tr("Extraer") == "Extraer"
    finally:
        i18n.set_language("es")
