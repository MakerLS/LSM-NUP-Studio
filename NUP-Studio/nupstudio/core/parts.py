"""NUP en partes (tarjetas FAT32): detección, lectura como un solo flujo y división.

Formas de nombrar soportadas (las mismas que leen NX2-Flow, N Launcher y BreRun):
  Juego.nup.001 / .002 ...     (7-Zip, HJSplit; también .000 o .00)
  Juego.nup.part1 / .part2
  Juego.nup.aa / .ab           (split de GNU)
  Juego.nu0 / Juego.nu1
  carpeta/00, 01, 02 ...       (carpeta "con nombre de juego" y partes sin nombre)
"""
from __future__ import annotations

import os
import re
import threading

from ..i18n import tr
from collections.abc import Callable

FAT32_PART_SIZE = 4_194_304_000          # 4000 MiB: lo que recomiendan BreRun / NX2-Flow
FAT32_MAX_FILE = (4 << 30) - 1           # FAT32 no admite archivos de 4 GiB o más
ROMFS_PART_SIZE = 0xFFFF0000             # partes de romfs.bin/ para kaiHEN (como NX2-Flow y N Launcher)


def needs_parts(size: int) -> bool:
    """¿Hace falta partir un archivo de este tamaño para una tarjeta FAT32?"""
    return size > FAT32_MAX_FILE


class PartsWriter:
    """Escribe un flujo como carpeta de partes «00», «01»… de part_size bytes (la última, lo que quede).
    Es lo que leen N Launcher (NUP en carpeta) y kaiHEN (romfs.bin/ en FAT32)."""

    def __init__(self, folder: str, part_size: int):
        os.makedirs(folder)
        self.folder, self.part_size = folder, part_size
        self.index, self.in_part, self.total = 0, 0, 0
        self.fh = None
        self.paths: list[str] = []
        self._next()

    def _next(self):
        if self.fh:
            self.fh.close()
        path = os.path.join(self.folder, f"{self.index:02d}")
        self.fh = open(path, "wb", buffering=1 << 20)
        self.paths.append(path)
        self.index += 1
        self.in_part = 0

    def write(self, data) -> None:
        mv = memoryview(data)
        while len(mv):
            if self.in_part == self.part_size:
                self._next()
            n = min(len(mv), self.part_size - self.in_part)
            self.fh.write(mv[:n])
            self.in_part += n
            self.total += n
            mv = mv[n:]

    def tell(self) -> int:
        return self.total

    def close(self) -> None:
        if self.fh:
            self.fh.close()
            self.fh = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
_PATTERNS = [
    (re.compile(r"^(?P<stem>.+\.nup)\.(?P<n>\d{1,4})$", re.I), "num"),
    (re.compile(r"^(?P<stem>.+\.nup)\.part(?P<n>\d{1,4})$", re.I), "part"),
    (re.compile(r"^(?P<stem>.+\.nup)\.(?P<n>[a-z]{2,3})$"), "letters"),
    (re.compile(r"^(?P<stem>.+)\.nu(?P<n>\d)$", re.I), "nux"),
]


def _letters_index(s: str) -> int:
    v = 0
    for ch in s:
        v = v * 26 + (ord(ch) - 97)
    return v


def find_parts(path: str) -> list[str]:
    """Dada una ruta (archivo .nup, una de sus partes o carpeta de partes), devuelve
    la lista ordenada de archivos que forman el contenedor."""
    if os.path.isdir(path):
        names = sorted((n for n in os.listdir(path) if re.fullmatch(r"\d{2,4}", n)), key=int)
        return [os.path.join(path, n) for n in names]
    folder, name = os.path.split(os.path.abspath(path))
    for rx, kind in _PATTERNS:
        m = rx.match(name)
        if not m:
            continue
        stem = m.group("stem")
        found: list[tuple[int, str]] = []
        for other in os.listdir(folder):
            mm = rx.match(other)
            if mm and mm.group("stem").lower() == stem.lower():
                n = mm.group("n")
                idx = _letters_index(n) if kind == "letters" else int(n)
                found.append((idx, os.path.join(folder, other)))
        found.sort()
        if len(found) >= 2:
            idxs = [i for i, _ in found]
            if idxs == list(range(idxs[0], idxs[0] + len(idxs))):
                return [p for _, p in found]
    return [path]


class MultiFile:
    """Lectura aleatoria sobre varias partes como si fuesen un único archivo."""

    def __init__(self, paths: list[str]):
        self.paths = paths
        self.sizes = [os.path.getsize(p) for p in paths]
        self.starts: list[int] = []
        acc = 0
        for s in self.sizes:
            self.starts.append(acc)
            acc += s
        self.size = acc
        self._fh = [open(p, "rb") for p in paths]
        self._lock = threading.Lock()       # seek+read: varios hilos leen a la vez

    def close(self) -> None:
        for f in self._fh:
            f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def pread(self, offset: int, n: int) -> bytes:
        if offset < 0 or offset + n > self.size:
            raise EOFError(tr("lectura fuera de rango") + f" ({offset}+{n} > {self.size})")
        with self._lock:
            return self._pread(offset, n)

    def _pread(self, offset: int, n: int) -> bytes:
        out = bytearray()
        i = 0
        while i + 1 < len(self.starts) and self.starts[i + 1] <= offset:
            i += 1
        while n > 0:
            rel = offset - self.starts[i]
            take = min(n, self.sizes[i] - rel)
            f = self._fh[i]
            f.seek(rel)
            chunk = f.read(take)
            if len(chunk) != take:
                raise EOFError(tr("parte truncada"))
            out += chunk
            offset += take
            n -= take
            i += 1
        return bytes(out)


def split_file(src: str, part_size: int = FAT32_PART_SIZE,
               progress: Callable[[int, int], None] | None = None,
               cancelled: Callable[[], bool] | None = None,
               style: str = "num", dest_dir: str | None = None,
               out_name: str | None = None) -> list[str]:
    """Divide src en partes. style: 'num' -> .001, 'folder' -> carpeta/00.
    dest_dir: dónde dejar las partes (por defecto, junto al original)."""
    total = os.path.getsize(src)
    count = max(1, -(-total // part_size))
    if style == "folder":
        folder = os.path.splitext(src)[0] + "_parts"
        os.makedirs(folder, exist_ok=False)
        names = [os.path.join(folder, f"{i:02d}") for i in range(count)]
    else:
        nm = out_name or os.path.basename(src)
        base = os.path.join(dest_dir, nm) if dest_dir else os.path.join(os.path.dirname(src), nm)
        if dest_dir:
            os.makedirs(dest_dir, exist_ok=True)
        names = [f"{base}.{i + 1:03d}" for i in range(count)]
    for n in names:
        if os.path.exists(n):
            raise FileExistsError(n)
    done = 0
    buf = 8 << 20
    with open(src, "rb") as fin:
        for n in names:
            left = min(part_size, total - done)
            with open(n, "wb") as fo:
                while left:
                    if cancelled and cancelled():
                        raise InterruptedError
                    c = fin.read(min(buf, left))
                    fo.write(c)
                    left -= len(c)
                    done += len(c)
                    if progress:
                        progress(done, total)
    return names
