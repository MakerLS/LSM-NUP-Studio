# SPDX-License-Identifier: GPL-3.0-or-later
# Adaptado de nx2-flow (https://github.com/Olmectron/nx2-flow), menu/source/extract.cpp,
# GPL-2.0-or-later, © Olmectron y colaboradores de nx2-flow. Ver THIRD_PARTY_NOTICES.md.
"""Carpeta de juego para nx2-flow (LayeredFS de kaiHEN), igual que la que hace el propio nx2-flow
al descomprimir un .nup en la consola (menu/source/extract.cpp: PlanNup, LayOut, WriteStubs, WriteInfo):

    <Nombre>/exefs/        los módulos de la capa más nueva que tiene «main» (la update más alta)
                           + un <módulo>.stub vacío por cada módulo del juego que no exista
    <Nombre>/romfs.bin     imagen RomFS: la base y, encima, los archivos de cada update (por versión)
    <Nombre>/info.txt      title_id, kind, title, publisher, version, save, journal
    <Nombre>/icon.jpg      icono · control.nacp

Los DLC no van: nx2-flow no los conserva al descomprimir para LayeredFS (van en el NUP).
"""
from __future__ import annotations

import os
import shutil
import struct

from ..i18n import tr
from . import format as F

# Módulos posibles de un ExeFS (los que faltan se marcan con <nombre>.stub vacío)
MODULES = ("rtld", "main", "subsdk0", "subsdk1", "subsdk2", "subsdk3", "subsdk4", "subsdk5", "subsdk6",
           "subsdk7", "subsdk8", "subsdk9", "sdk")
NONE32 = 0xFFFFFFFF
CHUNK = 8 << 20


class LayoutError(ValueError):
    pass


# --- nombre de carpeta (FolderNameFor) ---------------------------------------------------------
_PLAIN = "AAAAAAACEEEEIIIIDNOOOOO_OUUUUYTsaaaaaaaceeeeiiiidnooooo_ouuuuyty"


def folder_name_for(title: str, fallback: str) -> str:
    """Como nx2-flow: solo ASCII imprimible (la tarjeta rechaza algunos caracteres), «:» y parecidos
    -> « - », letras latinas con tilde -> sin tilde (é -> e), máx. 80 caracteres."""
    name: list[str] = []

    def put(ch: str):
        if ch == " " and (not name or name[-1] == " "):
            return
        if len(name) < 80:
            name.append(ch)

    for ch in title or "":
        code = ord(ch)
        if code in (0x3A, 0xA789, 0xFF1A, 0xFE13, 0x2236):
            put(" ")
            put("-")
            put(" ")
        elif 0x20 <= code < 0x7F and ch not in '\\/*?"<>|':
            put(ch)
        elif code in (0x3000, 0xA0):
            put(" ")
        elif 0xC0 <= code <= 0xFF and code not in (0xD7, 0xF7):
            put(_PLAIN[code - 0xC0])
    s = "".join(name).strip()
    s = s.rstrip(". ").lstrip(". ")
    return s or fallback


# --- tipo de juego (WriteInfo) ------------------------------------------------------------------
def first_word(nso: bytes) -> int:
    """Primera palabra del código de un NSO: 1 en el main de un juego de Switch 2; -1 si no se sabe."""
    if len(nso) < 0x100 or nso[:4] != b"NSO0":
        return -1
    flags, = struct.unpack_from("<I", nso, 0x0C)
    off, = struct.unpack_from("<I", nso, 0x10)
    packed, = struct.unpack_from("<I", nso, 0x60)
    if off + packed > len(nso) or packed < 4:
        return -1
    p = nso[off:off + packed]
    if not flags & 1:
        return struct.unpack_from("<I", p, 0)[0]
    if flags & 0x80 and p[:4] == b"ZBIC":
        return 1
    token = p[0]
    lit, at = token >> 4, 1
    if lit == 15:
        while True:
            if at >= packed:
                return -1
            b = p[at]
            at += 1
            lit += b
            if b != 255:
                break
    if lit < 4 or at + 4 > packed:
        return -1
    return struct.unpack_from("<I", p, at)[0]


def npdm_program_id(npdm: bytes) -> int:
    if len(npdm) < 0x80 or npdm[:4] != b"META":
        return 0
    at, = struct.unpack_from("<I", npdm, 0x70)
    if at + 0x18 > len(npdm) or npdm[at:at + 4] != b"ACI0":
        return 0
    return struct.unpack_from("<Q", npdm, at + 0x10)[0]


def game_kind(main: bytes, npdm: bytes, title_id: int) -> tuple[int, int, int]:
    """(kind, title_id, aspace). kind: 1 Switch, 2 nativo de Switch 2, 3 Switch 2 Edition, 4 Switch de 32 bits."""
    npdm_ok = len(npdm) > 0x0C and npdm[:4] == b"META"
    bits32 = npdm_ok and not (npdm[0x0C] & 1)
    aspace = (npdm[0x0C] >> 1) & 7 if npdm_ok else -1
    title = title_id or npdm_program_id(npdm)
    switch2 = not bits32 and first_word(main) == 1
    kind = 4 if bits32 else (1 if not switch2 else (2 if (title >> 56) == 0x04 else 3))
    return kind, title, aspace


def info_txt(title_id: int, kind: int, title: str, publisher: str, version: str,
             nacp: bytes | None, aspace: int = -1) -> str:
    save = journal = 0
    if nacp and len(nacp) >= 0x3090:
        save, journal = struct.unpack_from("<QQ", nacp, 0x3080)
    flat = lambda s: (s or "").replace("\n", " ").replace("\r", " ")  # noqa: E731
    out = ("# a game unpacked by nx2-flow for kaiHEN's LayeredFS\n"
           f"title_id={title_id:016x}\nkind={kind}\ntitle={flat(title)}\npublisher={flat(publisher)}\n"
           f"version={flat(version)}\nsave={save}\njournal={journal}\n")
    if kind == 4:
        out += f"aspace={aspace}\n"
    return out


# --- imagen RomFS (LayOut) ----------------------------------------------------------------------
def _name_hash(parent: int, name: bytes) -> int:
    h = (parent ^ 123456789) & NONE32
    for b in name:
        h = ((h >> 5) | (h << 27)) & NONE32
        h ^= b
    return h


def _buckets(n: int) -> int:
    if n < 3:
        return 3
    if n < 19:
        return n | 1
    while any(n % p == 0 for p in (2, 3, 5, 7, 11, 13, 17)):
        n += 1
    return n


def _pad4(n: int) -> int:
    return (n + 3) & ~3


def romfs_layout(files: dict[str, tuple[int, object]]):
    """files: "a/b/c.bin" -> (tamaño, origen). Devuelve (cabecera 0x200, [(origen, offset, tamaño)], cola, tamaño total),
    byte a byte como LayOut de nx2-flow (y tools/nup.py)."""
    root: dict = {"dirs": {}, "files": {}}
    for path in sorted(files, key=lambda s: s.encode("utf-8")):
        parts = path.split("/")
        d = root
        for i, name in enumerate(parts):
            nb = name.encode("utf-8")
            if i == len(parts) - 1:
                if nb in d["dirs"]:
                    raise LayoutError(f"{path}: " + tr("un archivo y una carpeta se llaman igual"))
                d["files"][nb] = files[path]
            else:
                if nb in d["files"]:
                    raise LayoutError(f"{path}: " + tr("un archivo y una carpeta se llaman igual"))
                d = d["dirs"].setdefault(nb, {"dirs": {}, "files": {}})
    # carpetas en anchura, cada una con las suyas por nombre (orden de bytes, como std::map)
    dirs = [{"name": b"", "parent": 0, "subs": [], "files": []}]
    nodes = [root]
    k = 0
    while k < len(nodes):
        n = nodes[k]
        for name in sorted(n["dirs"]):
            dirs.append({"name": name, "parent": k, "subs": [], "files": []})
            dirs[k]["subs"].append(len(dirs) - 1)
            nodes.append(n["dirs"][name])
        for name in sorted(n["files"]):
            size, src = n["files"][name]
            dirs[k]["files"].append((name, size, src))
        k += 1
    dir_at, at = [], 0
    for d in dirs:
        dir_at.append(at)
        at += 0x18 + _pad4(len(d["name"]))
    dirs_size = at
    file_at = [[] for _ in dirs]
    file_off = [[] for _ in dirs]
    order = []
    at = data = nfiles = 0
    for k, d in enumerate(dirs):
        for name, size, src in d["files"]:
            data = (data + 15) & ~15
            file_at[k].append(at)
            file_off[k].append(data)
            order.append((src, data, size))
            at += 0x20 + _pad4(len(name))
            data += size
            nfiles += 1
    files_size = at
    dir_hash = [NONE32] * _buckets(len(dirs))
    file_hash = [NONE32] * _buckets(nfiles)
    dir_table = bytearray(dirs_size)
    file_table = bytearray(files_size)
    for k, d in enumerate(dirs):
        sibling = NONE32
        if k:
            sibs = dirs[d["parent"]]["subs"]
            i = sibs.index(k)
            if i + 1 < len(sibs):
                sibling = dir_at[sibs[i + 1]]
        parent_at = dir_at[d["parent"]]
        h = _name_hash(parent_at, d["name"]) % len(dir_hash)
        struct.pack_into("<IIIIII", dir_table, dir_at[k], parent_at, sibling,
                         dir_at[d["subs"][0]] if d["subs"] else NONE32,
                         file_at[k][0] if d["files"] else NONE32, dir_hash[h], len(d["name"]))
        dir_table[dir_at[k] + 0x18:dir_at[k] + 0x18 + len(d["name"])] = d["name"]
        dir_hash[h] = dir_at[k]
        for j, (name, size, _src) in enumerate(d["files"]):
            fh = _name_hash(dir_at[k], name) % len(file_hash)
            e = file_at[k][j]
            nxt = file_at[k][j + 1] if j + 1 < len(d["files"]) else NONE32
            struct.pack_into("<IIQQII", file_table, e, dir_at[k], nxt, file_off[k][j], size, file_hash[fh], len(name))
            file_table[e + 0x20:e + 0x20 + len(name)] = name
            file_hash[fh] = e
    tables_at = (0x200 + data + 15) & ~15
    parts = [struct.pack(f"<{len(dir_hash)}I", *dir_hash), bytes(dir_table),
             struct.pack(f"<{len(file_hash)}I", *file_hash), bytes(file_table)]
    head = bytearray(0x200)
    struct.pack_into("<Q", head, 0, 0x50)
    where = tables_at
    for k, p in enumerate(parts):
        struct.pack_into("<QQ", head, 8 + 16 * k, where, len(p))
        where += len(p)
    struct.pack_into("<Q", head, 0x48, 0x200)
    tail = bytes(tables_at - 0x200 - data) + b"".join(parts)
    return bytes(head), order, tail, where


def write_romfs(out_path: str, files: dict[str, tuple[int, str]], progress=None, cancelled=None,
                fat32: bool = False) -> int:
    """Escribe romfs.bin con los archivos (ruta en el disco como origen). Devuelve su tamaño.
    fat32: si pasa del límite de FAT32, romfs.bin/ es una carpeta de partes 00, 01… (lo que lee kaiHEN)."""
    from .parts import ROMFS_PART_SIZE, PartsWriter, needs_parts
    head, order, tail, total = romfs_layout(files)
    done = 0
    split = fat32 and needs_parts(total)
    with (PartsWriter(out_path, ROMFS_PART_SIZE) if split else open(out_path, "wb")) as fo:
        fo.write(head)
        at = 0
        for src, offset, size in order:
            if offset > at:
                fo.write(bytes(offset - at))
            with open(src, "rb") as fi:
                left = size
                while left:
                    if cancelled and cancelled():
                        from .writer import Cancelled
                        raise Cancelled()
                    b = fi.read(min(CHUNK, left))
                    if not b:
                        raise IOError(f"{src}: " + tr("el archivo es más corto de lo esperado"))
                    fo.write(b)
                    left -= len(b)
                    done += len(b)
                    if progress:
                        progress((done, total, os.path.basename(src)))
            at = offset + size
        fo.write(tail)
        written = fo.tell()
    if written != total:
        raise IOError("romfs.bin: " + tr("{a} bytes en vez de {b}", a=written, b=total))
    return total


# --- la carpeta entera --------------------------------------------------------------------------
def plan(pkgs) -> tuple[dict[str, str], dict[str, tuple[int, str]]]:
    """(módulos ExeFS: nombre -> ruta, archivos RomFS: ruta -> (tamaño, ruta en disco)).
    Capas: la base y luego las updates por versión; los DLC no entran (como en nx2-flow)."""
    layers = [p for p in pkgs if int(p.kind) in (int(F.Kind.BASE), int(F.Kind.UPDATE))]
    layers.sort(key=lambda p: (int(p.kind) != int(F.Kind.BASE), p.version))
    if not layers:
        raise ValueError(tr("No hay juego base ni update: no se puede hacer la carpeta para nx2-flow."))
    modules: dict[str, str] = {}
    files: dict[str, tuple[int, str]] = {}
    for p in layers:
        ex = os.path.join(p.path, "exefs")
        if os.path.isdir(ex):
            mods = {n: os.path.join(ex, n) for n in sorted(os.listdir(ex)) if os.path.isfile(os.path.join(ex, n))}
            if "main" in mods:
                modules = mods
        ro = os.path.join(p.path, "romfs")
        for root, _d, names in os.walk(ro):
            for n in names:
                full = os.path.join(root, n)
                rel = os.path.relpath(full, ro).replace(os.sep, "/")
                files[rel] = (os.path.getsize(full), full)
    if "main" not in modules:
        raise ValueError(tr("El juego no tiene exefs/main: no se puede hacer la carpeta para nx2-flow."))
    return modules, files


def build_folder(dest: str, pkgs, title_id: int, title: str, publisher: str, version: str,
                 icon: bytes | None, nacp: bytes | None, progress=None, cancelled=None,
                 link=None, fat32: bool = False) -> str:
    """Crea dest/ (que no debe existir) con el formato de nx2-flow. link(src, dst): cómo poner los módulos
    del ExeFS (enlace duro o copia); el romfs.bin siempre se escribe nuevo."""
    modules, files = plan(pkgs)
    os.makedirs(os.path.join(dest, "exefs"))
    for name, src in modules.items():
        dst = os.path.join(dest, "exefs", name)
        (link or shutil.copy2)(src, dst)
    for m in MODULES:
        if not os.path.exists(os.path.join(dest, "exefs", m)):
            open(os.path.join(dest, "exefs", m + ".stub"), "wb").close()
    if files:
        write_romfs(os.path.join(dest, "romfs.bin"), files, progress, cancelled, fat32=fat32)
    else:
        os.makedirs(os.path.join(dest, "romfs"))          # sin archivos: nx2-flow pide romfs.bin o romfs/
    with open(os.path.join(dest, "exefs", "main"), "rb") as fh:
        main = fh.read()
    npdm = b""
    if os.path.exists(os.path.join(dest, "exefs", "main.npdm")):
        with open(os.path.join(dest, "exefs", "main.npdm"), "rb") as fh:
            npdm = fh.read()
    kind, tid, aspace = game_kind(main, npdm, title_id)
    with open(os.path.join(dest, "info.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(info_txt(tid, kind, title, publisher, version, nacp, aspace))
    if icon:
        with open(os.path.join(dest, "icon.jpg"), "wb") as fh:
            fh.write(icon)
    if nacp:
        with open(os.path.join(dest, "control.nacp"), "wb") as fh:
            fh.write(nacp)
    return dest
