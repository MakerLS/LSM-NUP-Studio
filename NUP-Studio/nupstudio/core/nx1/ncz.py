"""NCZ (el NCA comprimido de los NSZ/XCZ) -> NCA normal, igual que lo deshace nsz: los 0x4000 primeros
bytes van tal cual y el resto está en zstd (de una pieza o por bloques) sin cifrar; se vuelve a cifrar con
la clave y el contador que guarda cada sección. Así el resto del programa lo lee como cualquier NCA."""
from __future__ import annotations

import bisect
import struct

import zstandard

from ...i18n import tr
from . import Nx1Error
from .crypto import ctr_crypt
from .fs import Source

HEADER = 0x4000
CHUNK = 4 << 20


def is_ncz(name: str) -> bool:
    return name.lower().endswith(".ncz")


class _Reader:
    """Lectura secuencial de un Source."""

    def __init__(self, src: Source, at: int = 0):
        self.src, self.at = src, at

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.src.size - self.at
        n = min(n, self.src.size - self.at)
        d = self.src.read(self.at, n) if n > 0 else b""
        self.at += len(d)
        return d


def to_nca(src: Source, out_path: str, progress=None, cancelled=None) -> int:
    """Escribe el NCA en out_path. Devuelve su tamaño."""
    if src.read(HEADER, 8) != b"NCZSECTN":
        raise Nx1Error(tr("NCZ no válido"))
    count = struct.unpack("<Q", src.read(HEADER + 8, 8))[0]
    if count * 0x40 > src.size:                    # (una update con BKTR trae una sección por subsección: miles)
        raise Nx1Error(tr("NCZ no válido"))
    secs = []
    at = HEADER + 16
    for _ in range(count):
        off, size, ctype, _pad = struct.unpack("<QQQQ", src.read(at, 32))
        key, counter = src.read(at + 32, 16), src.read(at + 48, 16)
        secs.append((off, size, ctype, key, counter))
        at += 0x40
    secs.sort(key=lambda x: x[0])
    starts = [x[0] for x in secs]
    block = src.read(at, 8) == b"NCZBLOCK"
    total = max(o + s for o, s, *_ in secs) if secs else HEADER

    def check():
        if cancelled and cancelled():
            from ..writer import Cancelled
            raise Cancelled()

    with open(out_path, "wb") as fo:
        fo.write(src.read(0, HEADER))
        pos = HEADER

        def emit(data: bytes, pos: int) -> int:
            while data:
                j = bisect.bisect_right(starts, pos) - 1
                s = secs[j] if j >= 0 else None
                if s is None or not (s[0] <= pos < s[0] + s[1]):
                    raise Nx1Error(tr("NCZ no válido"))
                k = min(len(data), s[0] + s[1] - pos)
                part, data = data[:k], data[k:]
                if s[2] in (3, 4):
                    part = ctr_crypt(s[3], s[4][:8], pos, part)
                fo.write(part)
                pos += k
                if progress:
                    progress(k)
            return pos

        if block:
            _magic, _ver, _type, _unused, exp, nblocks, _dsize = struct.unpack("<8sBBBBIQ", src.read(at, 24))
            sizes = struct.unpack(f"<{nblocks}I", src.read(at + 24, 4 * nblocks))
            bsize = 1 << exp
            rd = at + 24 + 4 * nblocks
            dz = zstandard.ZstdDecompressor()
            for cs in sizes:
                check()
                data = src.read(rd, cs)
                rd += cs
                if len(data) < bsize:                        # los bloques que no ganan nada van sin comprimir
                    remaining = total - pos
                    if cs != min(bsize, remaining):
                        data = dz.decompress(data, max_output_size=bsize)
                pos = emit(data, pos)
        else:
            stream = zstandard.ZstdDecompressor().stream_reader(_Reader(src, at))
            while pos < total:
                check()
                data = stream.read(min(CHUNK, total - pos))
                if not data:
                    break
                pos = emit(data, pos)
        if pos != total:
            raise Nx1Error(tr("NCZ cortado o dañado"))
    return total
