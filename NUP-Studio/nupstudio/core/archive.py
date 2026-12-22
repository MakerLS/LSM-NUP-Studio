"""Publicación: carpeta TUNEADOS con los dos formatos TAL CUAL (sin trocear).

    TUNEADOS/[0400D1D02399A000]/[0400D1D02399A000][FILES]/Juego [v0] [RAW]/        (carpeta RAW)
    TUNEADOS/[0400D1D02399A000]/[0400D1D02399A000][NUP][RAW]/Juego [v0] [RAW].nup
    TUNEADOS/[0400D1D02399A000]/[0400D1D02399A000][NUP][ZSTD][MED]/Juego [v0] [ZSTD].nup  (MIN|MED|MAX, si se elige)
    TUNEADOS/[0400D1D02399A000]/[0400D1D02399A000][NUP][LZ4B]/Juego [v0] [LZ4B].nup  (si se marca)

El troceado en volúmenes 7z para distribuir se hace aparte (volumes_7z).

Rápido y sin tocar originales: lo publicado son ENLACES DUROS a los originales (instantáneo,
0 bytes extra; borrar TUNEADOS no afecta al original). Si el disco no admite enlaces duros
(exFAT/FAT32) o el original está en otra unidad, se copia como plan B. Se monta en una carpeta
temporal y al final se mueve a su sitio: nunca queda una publicación a medias.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable

from ..i18n import tr
from .parts import FAT32_PART_SIZE, PartsWriter, find_parts, needs_parts

ASSETS_BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "bin")
# Carpetas de TUNEADOS/[TID]/:  [TID][FILES]  ·  [TID][NUP][RAW]  ·  [TID][NUP][ZSTD][MIN|MED|MAX]  ·  [TID][NUP][LZ4B]
FILES_TAG = "FILES][NX2-FLOW"    # carpeta para NX2-Flow (LayeredFS)
RAW_FILES_TAG = "FILES][RAW"     # carpeta RAW tal cual (base/ updates/ dlc/)
NLAUNCHER_TAG = "FILES][N-LAUNCHER"   # carpeta para N Launcher (LayeredFS): switch/n-launcher/<titleid>/game
PREP_TAG = "NUP][LZ4B][NX2-FLOW"   # el NUP LZ4B preparado para NX2-Flow: el código + romfs.map, y el NUP dentro
NUP_TAG = "NUP][RAW"            # (el NUP por defecto: RAW)
NUP_ZSTD_TAG = "NUP][ZSTD"
LZ4B_TAG = "NUP][LZ4B"


def find_7z() -> str | None:
    """7zr.exe integrado (Windows) -> 7-Zip instalado -> 7z/7zz/7za/7zr del PATH."""
    if sys.platform == "win32":
        cands = [os.path.join(ASSETS_BIN, "7zr.exe")]
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                cands.append(os.path.join(os.environ[env], "7-Zip", "7z.exe"))
        for c in cands:
            if os.path.isfile(c):
                return c
    for name in ("7zz", "7z", "7za", "7zr"):
        p = shutil.which(name)
        if p:
            return p
    return None


def bundle_name(title_id: str | int, tag: str = "") -> str:
    """«[0400D1D02399A000]», «[0400D1D02399A000][NUP]», «[0400D1D02399A000][FILES]»"""
    tid = f"{title_id:016X}" if isinstance(title_id, int) else str(title_id).upper()
    if not re.fullmatch(r"[0-9A-F]{16}", tid):
        raise ValueError(tr("Title ID no válido: {tid}", tid=repr(title_id)))
    return f"[{tid}]" + (f"[{tag}]" if tag else "")


PUBLISH_DIR = "TUNEADOS"      # copia de trabajo: carpeta RAW (base/updates/dlc) + NUPs
FINAL_DIR = "SALIDA"          # lo que se sube: NUP elegido + carpeta (NX2-Flow o RAW)
SD_NLAUNCHER = "switch/n-launcher"   # dentro de SALIDA/[TID][FILES][N-LAUNCHER]: la ruta exacta de la SD
SD_GAMES = "nx2-flow/games"   # dentro de cada carpeta de SALIDA: la ruta exacta de la SD (NX2-Flow y N Launcher)
LIBRARY_DIR = "JUEGOTEKA"     # destino final de TUNEADOS\[TID] una vez publicado (se puede cambiar en Ajustes)


def publish_dir(site_dir: str, title_id, tag: str, area: str = PUBLISH_DIR) -> str:
    """<site>/TUNEADOS/[TID]/[TID][tag]  (o SALIDA/…)"""
    return os.path.join(site_dir, area, bundle_name(title_id), bundle_name(title_id, tag))


def precheck(site_dir: str, title_id, tag: str, area: str = PUBLISH_DIR) -> str:
    """ANTES de trabajar: la carpeta de destino no debe existir con contenido (no se pisa nada)."""
    d = publish_dir(site_dir, title_id, tag, area)
    if os.path.isdir(d) and os.listdir(d):
        raise FileExistsError(tr("Ya existe con contenido:\n{path}\nBórrala o muévela antes de seguir.", path=d))
    return d


def _report(progress, text):
    def cb(v):
        if progress:
            progress((v[0], v[1], text))
    return cb


# --- zona temporal con enlaces duros -----------------------------------------------
def _link_or_copy(src: str, dst: str, done: list, total: int, rep, cancelled) -> None:
    try:
        os.link(src, dst)                      # instantáneo, no ocupa espacio
        done[0] += os.path.getsize(src)
        rep((done[0], total))
        return
    except OSError:
        pass                                   # exFAT/FAT32 u otra unidad: copiar
    tmp = dst + ".tmp"
    try:
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            while c := fi.read(8 << 20):
                if cancelled and cancelled():
                    raise InterruptedError
                fo.write(c)
                done[0] += len(c)
                rep((done[0], total))
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _join_into(parts: list[str], dst: str, done: list, total: int, rep, cancelled) -> None:
    with open(dst, "wb") as fo:
        for p in parts:
            with open(p, "rb") as fi:
                while c := fi.read(8 << 20):
                    if cancelled and cancelled():
                        raise InterruptedError
                    fo.write(c)
                    done[0] += len(c)
                    rep((done[0], total))


def _split_into(parts: list[str], folder: str, done: list, total: int, rep, cancelled) -> None:
    """El NUP (entero o ya en partes) -> carpeta «folder» con partes 00, 01… de 4000 MiB."""
    with PartsWriter(folder, FAT32_PART_SIZE) as fo:
        for p in parts:
            with open(p, "rb") as fi:
                while c := fi.read(8 << 20):
                    if cancelled and cancelled():
                        raise InterruptedError
                    fo.write(c)
                    done[0] += len(c)
                    rep((done[0], total))


def _folder_size(folder: str) -> int:
    return sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(folder) for f in fs)


# --- 7-Zip ----------------------------------------------------------------------------
def volumes_7z(src_dir: str, archive_name: str, part_size: int, out_dir: str,
               progress: Callable | None = None, cancelled: Callable | None = None,
               level: int = 0) -> list[str]:
    """Empaqueta TODO lo que hay dentro de «src_dir» (sin la carpeta en sí) en
    «out_dir/<archive_name>.7z[.001…]». Así el nombre de las partes y el contenido son independientes."""
    exe = find_7z()
    if not exe:
        raise RuntimeError(tr("No se encontró 7-Zip (falta nupstudio/assets/bin/7zr.exe)"))
    src_dir = os.path.normpath(os.path.abspath(src_dir))
    items = sorted(os.listdir(src_dir))
    if not items:
        raise ValueError(tr("No hay nada que empaquetar"))
    os.makedirs(out_dir, exist_ok=True)
    out_dir = os.path.abspath(out_dir)
    archive = os.path.join(out_dir, archive_name + ".7z")
    if any(f.startswith(archive_name + ".7z") for f in os.listdir(out_dir)):
        raise FileExistsError(tr("Ya existen volúmenes «{name}.7z…» en {path}", name=archive_name, path=out_dir))
    total = _folder_size(src_dir)
    rep = _report(progress, f"7-Zip: {archive_name}")
    cmd = [exe, "a", "-t7z", f"-mx{level}", "-bsp1", "-bso0", "-y", "-sccUTF-8", archive, "--", *items]
    if total > part_size:
        cmd.insert(4, f"-v{part_size}b")
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # sin ventana de consola
    proc = subprocess.Popen(cmd, cwd=src_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    buf = b""
    try:
        while True:
            ch = proc.stdout.read(64)
            if not ch:
                break
            buf = (buf + ch)[-256:]
            m = re.findall(rb"(\d{1,3})%", buf)
            if m:
                rep((int(m[-1]) * total // 100, total))
            if cancelled and cancelled():
                raise InterruptedError
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait() != 0:
            raise RuntimeError(tr("7-Zip terminó con error {code}: {error}", code=proc.returncode, error=err.strip()[:300]))
    except BaseException:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for f in os.listdir(out_dir):          # quita volúmenes a medias
            if f.startswith(archive_name + ".7z"):
                try:
                    os.remove(os.path.join(out_dir, f))
                except OSError:
                    pass
        raise
    rep((total, total))
    return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir)
                  if f == archive_name + ".7z" or re.fullmatch(re.escape(archive_name) + r"\.7z\.\d{3}", f))


# --- publicar -------------------------------------------------------------------------
def _publish(tag: str, title_id, site_dir: str, fill, progress, cancelled, area: str = PUBLISH_DIR) -> list[str]:
    """Monta el contenido con fill(staging) en una zona temporal y la mueve a
    TUNEADOS/[TID]/[TID][tag] (o SALIDA/…). Devuelve lo que queda dentro.
    En SALIDA, lo de la consola va en «nx2-flow/games/» dentro de la carpeta: se copia tal cual a la raíz de la SD."""
    sub = ("" if area != FINAL_DIR or tag == RAW_FILES_TAG else SD_NLAUNCHER if tag == NLAUNCHER_TAG else SD_GAMES)
    out_dir = publish_dir(site_dir, title_id, tag, area)
    precheck(site_dir, title_id, tag, area)
    parent = os.path.dirname(out_dir)
    staging = os.path.join(parent, f".temp_{tag.replace('][', '_')}")
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    try:
        target = os.path.join(staging, *sub.split("/")) if sub else staging
        os.makedirs(target, exist_ok=True)
        fill(target)
        if os.path.isdir(out_dir):             # existe pero vacía (precheck ya lo comprobó)
            os.rmdir(out_dir)
        os.replace(staging, out_dir)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    inner = os.path.join(out_dir, *sub.split("/")) if sub else out_dir
    return sorted(os.path.join(inner, f) for f in os.listdir(inner))


def publish_nup(nup_paths: list[str], title_id, site_dir: str, progress=None, cancelled=None,
                names: list[str] | None = None, tag: str = NUP_TAG, area: str = PUBLISH_DIR,
                fat32: bool = False) -> list[str]:
    """TUNEADOS/[TID]/[TID][NUP][…]/Juego….nup. Un NUP en partes (FAT32) se une al publicarlo.
    fat32: el que pase del límite de FAT32 se publica como carpeta «Juego….nup/» con partes 00, 01…
    (como la lee N Launcher); el resto, igual que siempre."""
    def fill(staging):
        groups = []
        for p in nup_paths:
            parts = find_parts(p)
            groups.append((parts, os.path.basename(parts[0]).split(".nup")[0] + ".nup"))
        if names:                                   # nombre publicado (el original no cambia)
            groups = [(g[0], n) for g, n in zip(groups, names)]
        total = sum(os.path.getsize(x) for parts, _ in groups for x in parts)
        rep = _report(progress, tr("Publicando el NUP"))
        done = [0]
        for parts, name in groups:
            dst = os.path.join(staging, name)
            if fat32 and needs_parts(sum(os.path.getsize(x) for x in parts)):
                _split_into(parts, dst, done, total, rep, cancelled)
            elif len(parts) == 1:
                _link_or_copy(parts[0], dst, done, total, rep, cancelled)
            else:
                _join_into(parts, dst, done, total, rep, cancelled)
    return _publish(tag, title_id, site_dir, fill, progress, cancelled, area)


def publish_nx2flow(pkgs, title_id, site_dir: str, name: str, title: str, publisher: str, version: str,
                    icon: bytes | None, nacp: bytes | None, progress=None, cancelled=None,
                    fat32: bool = False) -> list[str]:
    """SALIDA/[TID]/[TID][FILES][NX2-FLOW]/nx2-flow/games/<name>/: carpeta para NX2-Flow (exefs enlazado, romfs.bin nuevo, info.txt)."""
    from . import nx2flow

    def fill(staging):
        link = lambda s, d: _link_or_copy(s, d, [0], 0, lambda v: None, cancelled)   # noqa: E731
        nx2flow.build_folder(os.path.join(staging, name), pkgs, int(title_id, 16) if isinstance(title_id, str)
                             else title_id, title, publisher, version, icon, nacp, progress, cancelled, link=link,
                             fat32=fat32)
    return _publish(FILES_TAG, title_id, site_dir, fill, progress, cancelled, FINAL_DIR)



def publish_nlauncher(pkgs, title_id, site_dir: str, title: str, publisher: str, version: str,
                      icon: bytes | None, nacp: bytes | None, progress=None, cancelled=None,
                      fat32: bool = False) -> list[str]:
    """SALIDA/[TID]/[TID][FILES][N-LAUNCHER]/switch/n-launcher/<titleid>/game/: lo que N Launcher extraería en la
    consola (exefs enlazado, romfs.bin nuevo, info.txt, icon.jpg) y el icono en switch/n-launcher/cache/<titleid>.jpg,
    de donde lo lee su lista; listo para copiar a la raíz de la SD."""
    from . import nx2flow
    tid = int(title_id, 16) if isinstance(title_id, str) else title_id

    def fill(staging):
        link = lambda s, d: _link_or_copy(s, d, [0], 0, lambda v: None, cancelled)   # noqa: E731
        home = os.path.join(staging, f"{tid:016x}")
        os.makedirs(home)
        nx2flow.build_nlauncher(os.path.join(home, "game"), pkgs, tid, title, publisher, version, icon, nacp,
                                progress, cancelled, link=link, fat32=fat32)
        if icon:      # la lista de N Launcher lee el icono solo de su caché: ahí directamente, como hace él al extraer
            os.makedirs(os.path.join(staging, "cache"), exist_ok=True)
            with open(os.path.join(staging, "cache", f"{tid:016x}.jpg"), "wb") as fh:
                fh.write(icon)
    return _publish(NLAUNCHER_TAG, title_id, site_dir, fill, progress, cancelled, FINAL_DIR)


def publish_nx2prep(nup_paths: list[list[str]], title_id, site_dir: str, name: str, title: str, publisher: str,
                    version: str, icon: bytes | None, nacp: bytes | None, progress=None, cancelled=None,
                    fat32: bool = False) -> list[str]:
    """SALIDA/[TID]/[TID][NUP][LZ4B][NX2-FLOW]/nx2-flow/games/<name>/: el juego para NX2-Flow «preparado»: el NUP
    dentro (game.nup, enlazado si se puede; en FAT32, si pasa de 4 GiB, carpeta game.nup/ con partes 00, 01…), su
    código y el mapa de sus archivos (romfs.map). nup_paths: cada NUP con sus partes."""
    from . import nx2prep
    tid = int(title_id, 16) if isinstance(title_id, str) else title_id

    def fill(staging):
        folder = os.path.join(staging, name)
        os.makedirs(folder)
        total = sum(os.path.getsize(x) for parts in nup_paths for x in parts)
        rep = _report(progress, tr("Poniendo el NUP en la carpeta"))
        done, placed = [0], []
        for k, parts in enumerate(nup_paths):
            dst = os.path.join(folder, nx2prep.NUP_NAME if k == 0 else f"game{k + 1}.nup")
            if fat32 and needs_parts(sum(os.path.getsize(x) for x in parts)):
                _split_into(parts, dst, done, total, rep, cancelled)
            elif len(parts) == 1:
                _link_or_copy(parts[0], dst, done, total, rep, cancelled)
            else:
                _join_into(parts, dst, done, total, rep, cancelled)
            placed.append(dst)
        nx2prep.build_prepared(folder, placed, "/" + SD_GAMES + "/" + name, tid, title, publisher, version, icon,
                               nacp, _report(progress, tr("Preparando para NX2-Flow (romfs.map)")), cancelled,
                               fat32=fat32)
    return _publish(PREP_TAG, title_id, site_dir, fill, progress, cancelled, FINAL_DIR)


RAW_SUBDIRS = ("base", "updates", "dlc")


def publish_raw_files(raw_folder: str, title_id, site_dir: str, name: str, progress=None, cancelled=None,
                      fat32: bool = False) -> list[str]:
    """SALIDA/[TID]/[TID][FILES][RAW]/<name>/: la carpeta RAW tal cual (base/, updates/, dlc/), enlazada si se
    puede. fat32: un archivo de más de 4 GiB pasa a ser una carpeta con su nombre y partes 00, 01…"""
    files = []
    for sub in RAW_SUBDIRS:
        top = os.path.join(raw_folder, sub)
        for r, _d, fs in os.walk(top):
            for f in sorted(fs):
                src = os.path.join(r, f)
                files.append((src, os.path.relpath(src, raw_folder)))
    total = sum(os.path.getsize(s) for s, _ in files)
    rep = _report(progress, tr("Copiando carpeta RAW a {folder}", folder=FINAL_DIR))

    def fill(staging):
        done = [0]
        for src, rel in files:
            dst = os.path.join(staging, name, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if fat32 and needs_parts(os.path.getsize(src)):
                _split_into([src], dst, done, total, rep, cancelled)
            else:
                _link_or_copy(src, dst, done, total, rep, cancelled)
    return _publish(RAW_FILES_TAG, title_id, site_dir, fill, progress, cancelled, FINAL_DIR)


def library_root(site_dir: str, custom: str | None = None) -> str:
    """Carpeta final (la juegoteca): la elegida en Ajustes o, por defecto, JUEGOTEKA junto al programa."""
    return custom.strip() if custom and custom.strip() else os.path.join(site_dir, LIBRARY_DIR)


def move_to_library(site_dir: str, title_id, library: str) -> str | None:
    """Mueve TUNEADOS/[TID] a <juegoteca>/[TID] (si ya había uno, se sustituye). Devuelve el destino, o None
    si no había nada en TUNEADOS."""
    src = os.path.dirname(publish_dir(site_dir, title_id, NUP_TAG))
    if not os.path.isdir(src):
        return None
    os.makedirs(library, exist_ok=True)
    dst = os.path.join(library, os.path.basename(src))
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.move(src, dst)
    return dst
