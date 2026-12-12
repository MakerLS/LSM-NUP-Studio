"""Lista los textos a traducir: el primer argumento literal de tr(...) y N_(...) en el paquete.

Cada subpaquete con carpeta ``locales/`` propia lleva sus textos en ella; el resto va a
``nupstudio/assets/locales``.

    python tools/i18n_keys.py            -> imprime las claves de cada catálogo (JSON)
    python tools/i18n_keys.py --check    -> qué falta o sobra en cada catálogo
"""
from __future__ import annotations

import ast
import json
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nupstudio"))
MAIN = os.path.join(ROOT, "assets", "locales")


def _owner(folder: str) -> str:
    """Carpeta de catálogos a la que pertenece un .py: la locales/ del subpaquete más cercano."""
    d = folder
    while d.startswith(ROOT) and d != ROOT:
        if os.path.isdir(os.path.join(d, "locales")):
            return os.path.join(d, "locales")
        d = os.path.dirname(d)
    return MAIN


def catalogs() -> dict[str, list[str]]:
    """carpeta de catálogos -> claves que usa su código."""
    out: dict[str, dict[str, None]] = {MAIN: {}}
    for d, _sub, files in os.walk(ROOT):
        for f in sorted(files):
            if not f.endswith(".py"):
                continue
            bucket = out.setdefault(_owner(d), {})
            tree = ast.parse(open(os.path.join(d, f), encoding="utf-8").read())
            for n in ast.walk(tree):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("tr", "N_")
                        and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                    bucket[n.args[0].value] = None
    return {k: list(v) for k, v in out.items()}


def keys() -> list[str]:
    return [k for ks in catalogs().values() for k in ks]


if __name__ == "__main__":
    cats = catalogs()
    if "--check" in sys.argv:
        sys.path.insert(0, os.path.join(ROOT, ".."))
        from nupstudio.i18n import DEFAULT, LANGS
        for folder, k in cats.items():
            print(os.path.relpath(folder, os.path.dirname(ROOT)))
            for code in LANGS:
                if code == DEFAULT:
                    continue
                p = os.path.join(folder, f"{code}.json")
                cat = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
                missing = [x for x in k if not cat.get(x)]
                extra = [x for x in cat if x not in k]
                print(f"  {code}: {len(k) - len(missing)}/{len(k)} · faltan {len(missing)} · sobran {len(extra)}")
    else:
        json.dump({os.path.relpath(f, ROOT): k for f, k in cats.items()}, sys.stdout, ensure_ascii=False, indent=1)
