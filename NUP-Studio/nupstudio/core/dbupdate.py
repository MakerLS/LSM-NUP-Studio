"""Al abrir el programa, en segundo plano, las bases de datos que usa se ponen al día si hace falta:

- titledb (nombres, editores e imágenes por Title ID): si no está o tiene más de una semana (~90 MB al
  bajarla; se guarda un índice pequeño).

Sin internet, se sigue con lo que hubiera. Lo que pasa queda en el registro."""
from __future__ import annotations

import os
import threading
import time

from .. import log

TITLEDB_MAX_AGE = 7 * 24 * 3600


def _age(path: str) -> float:
    try:
        return time.time() - os.path.getmtime(path)
    except OSError:
        return float("inf")


def update_all(cache_dir: str, titledb_region: str = "ES.es") -> dict:
    from .metasearch import titledb_cache_path, titledb_update
    done = {}
    p = titledb_cache_path(cache_dir, titledb_region)
    if _age(p) >= TITLEDB_MAX_AGE:
        try:
            n = titledb_update(cache_dir, titledb_region)
            done["titledb"] = n
            log.info("bases de datos: titledb %s al día (%d juegos)", titledb_region, n)
        except Exception as e:  # noqa: BLE001
            log.warn("bases de datos: titledb %s no se pudo actualizar: %s", titledb_region, e)
    return done


def start(cache_dir: str, titledb_region: str = "ES.es", on_done=None) -> threading.Thread:
    def run():
        res = update_all(cache_dir, titledb_region)
        if on_done:
            on_done(res)
    th = threading.Thread(target=run, name="dbupdate", daemon=True)
    th.start()
    return th
