"""Comprobación de que una carpeta de origen es un dump RAW utilizable.

RAW = archivos sueltos tal como los lee la consola (la compresión propia del juego —.zs, .dcx,
NSO con segmentos LZ4…— es parte del juego y está bien). NO es RAW si dentro hay contenedores o
archivos comprimidos que habría que extraer antes: .nup, .7z, .zip, .rar, .nsp, .nsz, .xci…
"""
from __future__ import annotations

import os
import re

from ..i18n import tr
from . import format as F
from .sources import DumpPackage, discover

CONTAINERS = re.compile(r"\.(nup|nup\.\d{3}|7z|7z\.\d{3}|zip|z\d\d|rar|r\d\d|part\d+\.rar|nsp|nsz|xci|xcz|"
                        r"ncz|nca|tar|gz|bz2|xz|zst)$", re.I)


def check_raw_folder(folder: str, pkgs: list[DumpPackage] | None = None) -> tuple[list[str], list[str]]:
    """(errores, avisos). Con errores no se debe publicar."""
    errors: list[str] = []
    warns: list[str] = []
    if pkgs is None:
        try:
            pkgs = discover(folder)
        except Exception as e:  # noqa: BLE001
            return [tr("No se pudo analizar: {error}", error=e)], []
    if not pkgs:
        errors.append(tr("No hay base/, updates/<versión>/, dlc/… ni exefs/ + romfs/: no es una carpeta de juego."))
    # contenedores / comprimidos dentro (no ejecutables tal cual)
    found = []
    for root, dirs, files in os.walk(folder):
        # lo de dentro de romfs/ y exefs/ es del juego (algunos juegos traen .zip/.gz propios): no se mira
        dirs[:] = [d for d in dirs if d.lower() not in ("romfs", "exefs")]
        for f in files:
            if CONTAINERS.search(f):
                found.append(os.path.relpath(os.path.join(root, f), folder))
    if found:
        errors.append(tr("Contiene archivos comprimidos/contenedores que hay que extraer antes: ")
                      + ", ".join(found[:5]) + (f" (+{len(found) - 5})" if len(found) > 5 else ""))
    for p in pkgs or []:
        if p.kind in (F.Kind.BASE, F.Kind.UPDATE):
            exefs = os.path.join(p.path, "exefs")
            if not os.path.isdir(exefs):
                (warns if p.kind == F.Kind.UPDATE else errors).append(f"{p.label}: " + tr("falta exefs/ (el programa)."))
            else:
                names = set(os.listdir(exefs))
                if "main" not in names:
                    errors.append(f"{p.label}: " + tr("falta exefs/main."))
                if "main.npdm" not in names:
                    warns.append(f"{p.label}: " + tr("falta exefs/main.npdm (Title ID desconocido)."))
            if p.kind == F.Kind.BASE and not os.path.isdir(os.path.join(p.path, "romfs")):
                warns.append(f"{p.label}: " + tr("no hay romfs/ (raro, pero puede ser)."))
        if p.damaged:
            errors.append(f"{p.label}: " + tr("ejecutables recortados ({files}), ¿copiados por FTP en modo texto?",
                                              files=", ".join(n for n, _ in p.damaged)))
    return errors, warns


def verify_folder(folder: str, pkgs: list[DumpPackage] | None = None, progress=None,
                  cancelled=None) -> tuple[list[str], list[str]]:
    """Verificación completa de una carpeta RAW antes de empaquetar: la estructura (check_raw_folder) y
    la lectura entera de cada archivo (que se pueda leer y mida lo que dice el sistema de archivos).
    Devuelve (errores, avisos), como check_raw_folder."""
    import time
    errors, warns = check_raw_folder(folder, pkgs)
    files = []
    for root, _dirs, names in os.walk(folder):
        for n in names:
            p = os.path.join(root, n)
            try:
                files.append((p, os.path.getsize(p)))
            except OSError as e:
                errors.append(tr("No se puede leer: {path} ({error})", path=os.path.relpath(p, folder), error=e))
    total = sum(s for _, s in files)
    done, last = 0, 0.0
    for p, size in files:
        got = 0
        try:
            with open(p, "rb") as fh:
                while b := fh.read(8 << 20):
                    got += len(b)
                    done += len(b)
                    if cancelled and cancelled():
                        from .writer import Cancelled
                        raise Cancelled()
                    now = time.monotonic()
                    if progress and now - last > 0.15:
                        last = now
                        progress((done, total, os.path.basename(p)))
        except OSError as e:
            errors.append(tr("No se puede leer: {path} ({error})", path=os.path.relpath(p, folder), error=e))
            continue
        if got != size:
            errors.append(tr("Lectura incompleta: {path} ({a} de {b} bytes)", path=os.path.relpath(p, folder),
                             a=got, b=size))
    if progress:
        progress((total, total, ""))
    return errors, warns
