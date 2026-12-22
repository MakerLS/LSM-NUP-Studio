"""Contenedores sin cifrar: PFS0 (NSP/NSZ y ExeFS), HFS0 (XCI/XCZ) y RomFS (ya descifrado)."""
from __future__ import annotations

import os
import struct
import threading
from dataclasses import dataclass

from ...i18n import tr
from . import Nx1Error


class Source:
    """Trozo [offset, offset+size) de un archivo, con lecturas por posición (sin estado compartido)."""

    def __init__(self, path: str, offset: int = 0, size: int | None = None, fh=None):
        self.path = path
        self.offset = offset
        self.size = os.path.getsize(path) - offset if size is None else size
        self._fh = fh
        self._lock = threading.Lock()

    def _file(self):
        if self._fh is None:
            self._fh = open(self.path, "rb")
        return self._fh

    def read(self, at: int, n: int) -> bytes:
        if at < 0 or at > self.size:
            raise Nx1Error(tr("Lectura fuera del archivo: {path}", path=os.path.basename(self.path)))
        n = max(0, min(n, self.size - at))
        with self._lock:
            fh = self._file()
            fh.seek(self.offset + at)
            data = fh.read(n)
        if len(data) != n:
            raise Nx1Error(tr("El archivo está cortado: {path}", path=os.path.basename(self.path)))
        return data

    def sub(self, at: int, size: int) -> "Source":
        if at + size > self.size:
            raise Nx1Error(tr("El archivo está cortado: {path}", path=os.path.basename(self.path)))
        return Source(self.path, self.offset + at, size, self._file())

    def close(self):
        if self._fh is not None:
            self._fh.close()
            self._fh = None


@dataclass
class Entry:
    name: str
    offset: int          # dentro del contenedor (ya sumada la cabecera)
    size: int


def parse_pfs0(read, size: int | None = None) -> list[Entry]:
    """read(at, n) -> bytes. Lista de archivos de un PFS0 (offsets absolutos dentro de él)."""
    head = read(0, 0x10)
    if head[:4] != b"PFS0":
        raise Nx1Error(tr("No es un NSP/PFS0 válido"))
    n, strsize = struct.unpack_from("<II", head, 4)
    if n > 100000:
        raise Nx1Error(tr("No es un NSP/PFS0 válido"))
    table = read(0x10, n * 0x18 + strsize)
    strings = table[n * 0x18:]
    data = 0x10 + n * 0x18 + strsize
    out = []
    for i in range(n):
        off, sz, noff, _r = struct.unpack_from("<QQII", table, i * 0x18)
        end = strings.find(b"\0", noff)
        out.append(Entry(strings[noff:end if end >= 0 else None].decode("utf-8", "replace"), data + off, sz))
    if size is not None and any(e.offset + e.size > size for e in out):
        raise Nx1Error(tr("El NSP está cortado o dañado"))
    return out


def parse_hfs0(read) -> list[Entry]:
    head = read(0, 0x10)
    if head[:4] != b"HFS0":
        raise Nx1Error(tr("No es un XCI válido (falta HFS0)"))
    n, strsize = struct.unpack_from("<II", head, 4)
    if n > 100000:
        raise Nx1Error(tr("No es un XCI válido (falta HFS0)"))
    table = read(0x10, n * 0x40 + strsize)
    strings = table[n * 0x40:]
    data = 0x10 + n * 0x40 + strsize
    out = []
    for i in range(n):
        off, sz, noff = struct.unpack_from("<QQI", table, i * 0x40)
        end = strings.find(b"\0", noff)
        out.append(Entry(strings[noff:end if end >= 0 else None].decode("utf-8", "replace"), data + off, sz))
    return out


def open_container(path: str) -> tuple[Source, list[Entry], str]:
    """(archivo, sus NCA/tickets…, tipo «nsp»/«xci»). Se mira el contenido, no la extensión."""
    src = Source(path)
    head = src.read(0, min(0x200, src.size))
    if head[:4] == b"PFS0":
        return src, parse_pfs0(src.read, src.size), "nsp"
    for base in (0, 0x1000):                       # XCI normal, o con los 0x1000 bytes de «key area» delante
        if src.size >= base + 0x200 and src.read(base + 0x100, 4) == b"HEAD":
            hoff = struct.unpack("<Q", src.read(base + 0x130, 8))[0] + base
            root = parse_hfs0(lambda at, n: src.read(hoff + at, n))
            sec = next((e for e in root if e.name == "secure"), None)
            if sec is None:
                raise Nx1Error(tr("El XCI no tiene partición «secure»"))
            soff = hoff + sec.offset
            items = parse_hfs0(lambda at, n: src.read(soff + at, n))
            return src, [Entry(e.name, soff + e.offset, e.size) for e in items], "xci"
    src.close()
    raise Nx1Error(tr("No es un NSP, NSZ, XCI ni XCZ: {name}", name=os.path.basename(path)))


# ---------------------------------------------------------------------------------------- RomFS
@dataclass
class RomFile:
    path: str            # «dir/sub/archivo»
    offset: int          # dentro de la imagen RomFS
    size: int


def romfs_files(read) -> list[RomFile]:
    """read(at, n) sobre la imagen RomFS ya descifrada. Todos sus archivos (ruta, offset, tamaño)."""
    h = read(0, 0x50)
    vals = struct.unpack_from("<10Q", h, 0)
    if vals[0] != 0x50:
        raise Nx1Error(tr("RomFS no válido (¿claves equivocadas?)"))
    _hs, _dho, _dhs, dmo, dms, _fho, _fhs, fmo, fms, data = vals
    if dms > 1 << 30 or fms > 1 << 30:
        raise Nx1Error(tr("RomFS no válido (¿claves equivocadas?)"))
    dirs = read(dmo, dms)
    files = read(fmo, fms)
    out: list[RomFile] = []
    EMPTY = 0xFFFFFFFF
    stack = [(0, "")]
    seen = set()
    while stack:
        doff, prefix = stack.pop()
        if doff in seen or doff + 0x18 > len(dirs):
            continue
        seen.add(doff)
        _parent, sibling, child, ffile, _hash, nlen = struct.unpack_from("<6I", dirs, doff)
        name = dirs[doff + 0x18:doff + 0x18 + nlen].decode("utf-8", "replace")
        here = prefix + name + "/" if (doff != 0 and name) else prefix
        if sibling != EMPTY:
            stack.append((sibling, prefix))
        if child != EMPTY:
            stack.append((child, here))
        f = ffile
        guard = 0
        while f != EMPTY and f + 0x20 <= len(files) and guard < 10_000_000:
            guard += 1
            _p, fsib, off, size, _h, fn = struct.unpack_from("<IIQQII", files, f)
            fname = files[f + 0x20:f + 0x20 + fn].decode("utf-8", "replace")
            out.append(RomFile(here + fname, data + off, size))
            f = fsib
    return out
