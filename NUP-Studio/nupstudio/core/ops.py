"""Operaciones de alto nivel: extraer, verificar, dividir por paquetes."""
from __future__ import annotations

import concurrent.futures as cf
import os
import shutil
import threading
import time
from collections.abc import Callable

from ..i18n import tr
from . import format as F
from .reader import NupError, NupReader, Package
from .writer import Cancelled, Progress, ProgressCb

EXTRACT_WORKERS = 8
CHUNK_W = 1 << 20


def package_folder(r: NupReader, pkg: Package) -> str:
    """Ruta relativa en formato «dump» que se puede volver a empaquetar."""
    k = pkg.rec.kind
    if k == F.Kind.BASE:
        return "base"
    if k == F.Kind.UPDATE:
        return f"updates/{pkg.rec.version}"
    if k == F.Kind.ADDON:
        same = [p for p in r.packages if p.rec.kind == k and p.rec.title_id == pkg.rec.title_id]
        return f"dlc/{pkg.rec.title_id:016x}/{same.index(pkg)}"
    return f"package_{pkg.index}"


def plan_extract(r: NupReader) -> list[tuple[str, int]]:
    """Lista de (ruta_relativa_destino, índice_archivo): el NUP entero (base/, updates/<v>/, dlc/<id>/)."""
    plan: list[tuple[str, int]] = []
    for pkg in r.packages:
        top = package_folder(r, pkg)
        for rel, idx in r.package_files(pkg):
            plan.append((f"{top}/{rel}", idx))
    return plan


def extract(r: NupReader, dest: str, plan: list[tuple[str, int]], *,
            progress: ProgressCb | None = None,
            cancelled: Callable[[], bool] | None = None,
            write_meta: bool = True, app_meta=None) -> int:
    total = sum(r.files[i].size for _, i in plan)
    probe = os.path.abspath(dest)
    while not os.path.exists(probe):          # primer antecesor que exista (dest aún no existe)
        probe = os.path.dirname(probe)
    free = shutil.disk_usage(probe).free
    if total > free:
        raise NupError(tr("Espacio insuficiente: hacen falta {need} GiB y hay {free} GiB libres",
                          need=f"{total / 2**30:.2f}", free=f"{free / 2**30:.2f}"))
    prog = Progress(total)
    last = [0.0]
    lock = threading.Lock()
    stop = threading.Event()                  # un fallo o una cancelación paran a los demás hilos
    dest_abs = os.path.abspath(dest)
    jobs: list[tuple[str, str, int]] = []
    for rel, idx in plan:
        out = os.path.abspath(os.path.join(dest_abs, *rel.split("/")))
        if os.path.commonpath([out, dest_abs]) != dest_abs:
            raise NupError(tr("Ruta peligrosa rechazada: {path}", path=rel))
        jobs.append((rel, out, idx))
    for d in sorted({os.path.dirname(o) for _, o, _ in jobs}):
        os.makedirs(d, exist_ok=True)

    def advance(n: int, rel: str) -> None:
        with lock:
            prog.done += n
            prog.current = rel
            now = time.monotonic()
            emit = progress and now - last[0] > 0.15
            if emit:
                last[0] = now
        if emit:
            progress(prog)

    def one(rel: str, out: str, idx: int) -> None:
        tmp = out + ".part"
        try:
            with open(tmp, "wb", buffering=CHUNK_W) as fh:
                for chunk in r.iter_file(idx, verify=True):
                    if stop.is_set():
                        raise Cancelled()
                    if cancelled and cancelled():
                        stop.set()
                        raise Cancelled()
                    fh.write(chunk)
                    advance(len(chunk), rel)
            os.replace(tmp, out)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    # Varios archivos a la vez: con miles de archivos el cuello de botella es crear/cerrar cada
    # uno (antivirus, indexador, sistema de archivos), no la CPU ni el disco.
    with cf.ThreadPoolExecutor(max_workers=EXTRACT_WORKERS) as ex:
        futs = [ex.submit(one, *j) for j in jobs]
        try:
            for f in cf.as_completed(futs):
                f.result()
        except BaseException:
            stop.set()
            for f in futs:
                f.cancel()
            raise
    if write_meta:
        from .metaedit import app_meta_from_nup, write_sidecars
        write_sidecars(dest_abs, app_meta or app_meta_from_nup(r))
    if progress:
        progress(prog)
    return len(plan)


def verify(r: NupReader, deep: bool = True, progress: ProgressCb | None = None,
           cancelled: Callable[[], bool] | None = None) -> list[str]:
    """Devuelve la lista de problemas (vacía = OK). El TOC ya se validó al abrir."""
    problems: list[str] = []
    for p in r.packages:
        try:
            list(r.walk(p.rec.root_dir))
        except NupError as e:
            problems.append(tr("Paquete {i}: {error}", i=p.index, error=e))
    if not deep:
        return problems
    total = sum(f.size for f in r.files)
    prog = Progress(total)
    last = [0.0]
    checked: set[tuple] = set()
    for idx, fr in enumerate(r.files):
        key = (fr.extent_offset, fr.extent_size, fr.sha256)
        prog.current = fr.name.decode("utf-8", "replace")
        if fr.size and key in checked:
            prog.done += fr.size
            continue
        try:
            for chunk in r.iter_file(idx, verify=True):
                prog.done += len(chunk)
                if cancelled and cancelled():
                    raise Cancelled()
                now = time.monotonic()
                if progress and now - last[0] > 0.15:
                    last[0] = now
                    progress(prog)
            checked.add(key)
        except NupError as e:
            problems.append(str(e))
    if progress:
        progress(prog)
    return problems
