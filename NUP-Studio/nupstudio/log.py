"""Registro de todo lo que pasa, para depurar: logs\\NUPStudio_AAAA-MM-DD.log junto al programa (uno por día; se
guardan los de los últimos 30 días). Solo texto: rutas, pasos, resultados y errores con su traza. Nunca claves,
title keys ni datos de cuentas."""
from __future__ import annotations

import datetime
import glob
import logging
import os
import threading
import traceback

LOG_DIR = "logs"
KEEP_DAYS = 30
_lock = threading.Lock()
_logger: logging.Logger | None = None


def _base() -> str:
    import sys
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def logger() -> logging.Logger:
    global _logger
    with _lock:
        if _logger is None:
            lg = logging.getLogger("nupstudio")
            lg.setLevel(logging.DEBUG)
            lg.propagate = False
            try:
                d = os.environ.get("NUPSTUDIO_LOG_DIR") or os.path.join(_base(), LOG_DIR)   # (las pruebas, aparte)
                os.makedirs(d, exist_ok=True)
                path = os.path.join(d, f"NUPStudio_{datetime.date.today():%Y-%m-%d}.log")
                h = logging.FileHandler(path, encoding="utf-8")
                h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s [%(threadName)s] %(message)s"))
                lg.addHandler(h)
                _cleanup(d)
            except OSError:
                lg.addHandler(logging.NullHandler())
            _logger = lg
        return _logger


def _cleanup(d: str) -> None:
    limit = datetime.datetime.now().timestamp() - KEEP_DAYS * 86400
    for p in glob.glob(os.path.join(d, "NUPStudio_*.log")):
        try:
            if os.path.getmtime(p) < limit:
                os.remove(p)
        except OSError:
            pass


def info(msg: str, *args) -> None:
    logger().info(msg, *args)


def debug(msg: str, *args) -> None:
    logger().debug(msg, *args)


def warn(msg: str, *args) -> None:
    logger().warning(msg, *args)


def error(msg: str, *args, exc: BaseException | None = None) -> None:
    lg = logger()
    lg.error(msg, *args)
    if exc is not None:
        lg.error("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip())
