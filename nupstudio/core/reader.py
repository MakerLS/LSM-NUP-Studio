"""Lector NUP v1 (codecs 0 raw, 1 zstd, 2 LZ4B) con soporte de partes."""
from __future__ import annotations

import hashlib
import struct
from collections.abc import Iterator
from dataclasses import dataclass

from ..i18n import tr
from . import format as F
from .meta import parse_meta
from .parts import MultiFile, find_parts

try:
    import zstandard
except ImportError:  # pragma: no cover
    zstandard = None
try:
    import lz4.block as lz4block
except ImportError:  # pragma: no cover
    lz4block = None

CHUNK = 4 << 20


class NupError(Exception):
    pass


class _ExtentReader:
    """Vista de solo lectura (file-like) de un tramo del NUP, para descomprimir en flujo."""

    def __init__(self, f: MultiFile, offset: int, size: int):
        self.f, self.off, self.left = f, offset, size

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0 or n > self.left:
            n = self.left
        if n <= 0:
            return b""
        b = self.f.pread(self.off, n)
        self.off += n
        self.left -= n
        return b

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        pass


@dataclass
class Package:
    index: int
    rec: F.PackageRec
    meta: F.Meta

    @property
    def kind_label(self) -> str:
        try:
            return tr(F.KIND_LABEL[F.Kind(self.rec.kind)])
        except ValueError:
            return tr("tipo {n}", n=self.rec.kind)

    @property
    def title_id_hex(self) -> str:
        return f"{self.rec.title_id:016X}"

    @property
    def standalone(self) -> bool:
        return bool(self.rec.flags & F.PKG_FLAG_STANDALONE_UPDATE)


class NupReader:
    def __init__(self, path: str):
        self.path = path
        self.parts = find_parts(path)
        self.f = MultiFile(self.parts)
        try:
            self._parse()
        except Exception:
            self.f.close()
            raise

    # -- ciclo de vida --------------------------------------------------------
    def close(self) -> None:
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # -- parseo ---------------------------------------------------------------
    def _parse(self) -> None:
        if self.f.size < F.HEADER_SIZE:
            raise NupError(tr("Archivo demasiado pequeño para ser un NUP"))
        sb = self.f.pread(0, F.HEADER_SIZE)
        (magic, hsize, hver, toc_off, toc_size, toc_sha, blob_off, fsize,
         npkg, flags, uuid, _r) = F.SUPER.unpack(sb)
        if magic != F.MAGIC:
            raise NupError(tr("Firma incorrecta ({magic}); no es un NUP v1", magic=repr(magic)))
        if hsize < F.HEADER_SIZE or toc_off != hsize:
            raise NupError(tr("Superbloque inválido (header_size/toc_offset)"))
        if flags != 0:
            raise NupError(tr("Flags de superbloque desconocidos: {flags}", flags=f"{flags:#x}"))
        if fsize != self.f.size:
            raise NupError(tr("Tamaño declarado {a} ≠ real {b} (¿copia incompleta o falta una parte?)",
                              a=f"{fsize:,}", b=f"{self.f.size:,}"))
        if blob_off % 16 or blob_off < toc_off + toc_size:
            raise NupError(tr("blob_offset inválido"))
        self.header_version = hver
        self.toc_offset, self.toc_size, self.blob_offset = toc_off, toc_size, blob_off
        self.uuid = uuid
        toc = self.f.pread(toc_off, toc_size)
        self.toc_ok = hashlib.sha256(toc).digest() == toc_sha
        if not self.toc_ok:
            raise NupError(tr("El SHA-256 del TOC no coincide: contenedor dañado"))
        tmagic, tnpkg, ndirs, nfiles, pool_off, pool_size, _ = F.TOC_HEAD.unpack_from(toc, 0)
        if tmagic != F.TOC_MAGIC or tnpkg != npkg or npkg < 1:
            raise NupError(tr("Cabecera del TOC inválida"))
        pos = F.TOC_HEAD_SIZE
        end_records = pos + npkg * F.PKG_SIZE + ndirs * F.DIR_SIZE + nfiles * F.FILE_SIZE
        if end_records > len(toc) or pool_off + pool_size > len(toc):
            raise NupError(tr("TOC truncado"))
        pool = toc[pool_off:pool_off + pool_size]

        def name(off: int, ln: int) -> bytes:
            if off + ln > len(pool):
                raise NupError(tr("Nombre fuera del string pool"))
            return pool[off:off + ln]

        self.packages: list[Package] = []
        for i in range(npkg):
            (tid, root, exefs, romfs, ver, kind, pflags, _a, _b, mo, ms, _c) = F.PKG.unpack_from(toc, pos)
            pos += F.PKG_SIZE
            rec = F.PackageRec(tid, root, exefs, romfs, ver, kind, pflags, mo, ms)
            meta = F.Meta()
            if mo and ms:
                if mo + ms > self.f.size:
                    raise NupError(tr("Metadatos del paquete {i} fuera del archivo", i=i))
                meta = parse_meta(self.f.pread(mo, ms))
            self.packages.append(Package(i, rec, meta))
        self.dirs: list[F.DirRec] = []
        for _ in range(ndirs):
            no, nl, fc, cc, _r2 = F.DIR.unpack_from(toc, pos)
            pos += F.DIR_SIZE
            self.dirs.append(F.DirRec(name(no, nl), fc, cc))
        self.files: list[F.FileRec] = []
        for _ in range(nfiles):
            no, nl, size, eo, es, sha, codec, cflags, _r3, _r4 = F.FILE.unpack_from(toc, pos)
            pos += F.FILE_SIZE
            fr = F.FileRec(name(no, nl), size, eo, es, sha, codec, cflags)
            if codec not in (0, 1, 2):
                raise NupError(tr("Códec desconocido {codec} en {name}", codec=codec, name=repr(fr.name)))
            if es and (eo < blob_off or eo + es > self.f.size):
                raise NupError(tr("Extensión fuera de rango en {name}", name=repr(fr.name)))
            self.files.append(fr)
        nslots = sum(d.child_count for d in self.dirs)
        if pos + nslots * 4 > len(toc):
            raise NupError(tr("Array de hijos truncado"))
        self.children = list(struct.unpack_from(f"<{nslots}I", toc, pos)) if nslots else []
        for d in self.dirs:
            if d.first_child + d.child_count > len(self.children):
                raise NupError(tr("Rango de hijos inválido"))
        for p in self.packages:
            for d in (p.rec.root_dir, p.rec.exefs_dir, p.rec.romfs_dir):
                if d != F.NO_DIR and d >= len(self.dirs):
                    raise NupError(tr("Paquete apunta a un directorio inexistente"))

    # -- árbol ------------------------------------------------------------------
    def node_children(self, dir_index: int) -> list[tuple[bool, int]]:
        """[(es_dir, índice)] de un directorio."""
        d = self.dirs[dir_index]
        out = []
        nd = len(self.dirs)
        for nid in self.children[d.first_child:d.first_child + d.child_count]:
            out.append((True, nid) if nid < nd else (False, nid - nd))
        return out

    def walk(self, dir_index: int, prefix: str = "", _seen: set | None = None
             ) -> Iterator[tuple[str, int | None]]:
        """Recorre en profundidad: (ruta_relativa, índice_archivo | None si es dir)."""
        seen = _seen if _seen is not None else set()
        if dir_index in seen:
            raise NupError(tr("Bucle en el árbol de directorios"))
        seen.add(dir_index)
        for is_dir, idx in self.node_children(dir_index):
            if is_dir:
                nm = safe_name(self.dirs[idx].name)
                path = f"{prefix}{nm}/"
                yield path, None
                yield from self.walk(idx, path, seen)
            else:
                yield prefix + safe_name(self.files[idx].name), idx

    def package_files(self, pkg: Package, sub: int | None = None) -> list[tuple[str, int]]:
        start = pkg.rec.root_dir if sub is None else sub
        return [(p, i) for p, i in self.walk(start) if i is not None]

    def dir_file_set(self, dir_index: int) -> set[int]:
        if dir_index == F.NO_DIR:
            return set()
        return {i for _, i in self.walk(dir_index) if i is not None}

    def app_meta(self) -> tuple[Package, F.Meta]:
        """Paquete que lleva los metadatos de la aplicación (base o el primero)."""
        for p in self.packages:
            if p.rec.kind == F.Kind.BASE:
                return p, p.meta
        return self.packages[0], self.packages[0].meta

    # -- datos ------------------------------------------------------------------
    def iter_file(self, idx: int, verify: bool = True) -> Iterator[bytes]:
        """Devuelve el contenido descomprimido en trozos. Verifica SHA-256 al final."""
        fr = self.files[idx]
        h = hashlib.sha256() if verify else None
        produced = 0
        if fr.size == 0:
            gen: Iterator[bytes] = iter(())
        elif fr.codec == F.Codec.RAW:
            gen = self._iter_raw(fr.extent_offset, fr.extent_size)
        elif fr.codec == F.Codec.ZSTD:
            gen = self._iter_zstd(fr)
        elif fr.codec == F.Codec.LZ4B:
            gen = self._iter_lz4b(fr)
        else:
            raise NupError(tr("Códec {codec} no soportado", codec=fr.codec))
        for chunk in gen:
            produced += len(chunk)
            if h:
                h.update(chunk)
            yield chunk
        if produced != fr.size:
            raise NupError(f"{safe_name(fr.name)}: " + tr("tamaño {a} ≠ {b}", a=produced, b=fr.size))
        if h and h.digest() != fr.sha256:
            raise NupError(f"{safe_name(fr.name)}: " + tr("SHA-256 no coincide (dato dañado)"))

    def _iter_raw(self, off: int, size: int) -> Iterator[bytes]:
        while size:
            n = min(CHUNK, size)
            yield self.f.pread(off, n)
            off += n
            size -= n

    def _iter_zstd(self, fr: F.FileRec) -> Iterator[bytes]:
        """Salida en trozos de CHUNK como máximo: un archivo muy comprimible (relleno de ceros…)
        no se descomprime de golpe en memoria."""
        if zstandard is None:
            raise NupError(tr("Falta el módulo 'zstandard'"))
        src = _ExtentReader(self.f, fr.extent_offset, fr.extent_size)
        with zstandard.ZstdDecompressor().stream_reader(src, read_size=CHUNK,
                                                         read_across_frames=True,
                                                         closefd=False) as sr:
            while True:
                out = sr.read(CHUNK)
                if not out:
                    break
                yield out

    def lz4b_table(self, fr: F.FileRec) -> tuple[int, list[int]]:
        head = self.f.pread(fr.extent_offset, F.LZ4B_HEAD.size)
        magic, shift, nblocks, flags = F.LZ4B_HEAD.unpack(head)
        if magic != F.LZ4B_MAGIC or flags != 0 or not 12 <= shift <= 16:
            raise NupError(tr("Cabecera LZ4B inválida en {name}", name=safe_name(fr.name)))
        if nblocks != -(-fr.size // (1 << shift)):
            raise NupError(tr("LZ4B: número de bloques incoherente"))
        tbl = self.f.pread(fr.extent_offset + F.LZ4B_HEAD.size, (nblocks + 1) * 8)
        offs = list(struct.unpack(f"<{nblocks + 1}Q", tbl))
        if offs[0] != 16 + (nblocks + 1) * 8 or offs[-1] != fr.extent_size:
            raise NupError(tr("LZ4B: tabla de offsets incoherente"))
        return shift, offs

    def _iter_lz4b(self, fr: F.FileRec) -> Iterator[bytes]:
        if lz4block is None:
            raise NupError(tr("Falta el módulo 'lz4'"))
        shift, offs = self.lz4b_table(fr)
        bs = 1 << shift
        done = 0
        # lee en lotes de ~4 MiB de datos empaquetados
        i, n = 0, len(offs) - 1
        while i < n:
            j = i
            # lote acotado por lo empaquetado Y por lo descomprimido (bloques muy comprimidos)
            while j < n and offs[j + 1] - offs[i] < CHUNK and (j + 1 - i) * bs <= CHUNK:
                j += 1
            j = max(j, i + 1)
            blob = self.f.pread(fr.extent_offset + offs[i], offs[j] - offs[i])
            out = bytearray()
            for b in range(i, j):
                raw_len = min(bs, fr.size - done)
                s, e = offs[b] - offs[i], offs[b + 1] - offs[i]
                blk = blob[s:e]
                if not 0 < len(blk) <= raw_len:
                    raise NupError(tr("LZ4B: bloque de longitud inválida"))
                out += blk if len(blk) == raw_len else lz4block.decompress(blk, uncompressed_size=raw_len)
                done += raw_len
            yield bytes(out)
            i = j

    # -- estadísticas -------------------------------------------------------------
    def stats(self) -> dict:
        s = {"files": len(self.files), "unpacked": 0, "stored": 0,
             "by_codec": {c: [0, 0, 0] for c in (0, 1, 2)},  # n, unpacked, stored
             "largest_zstd": (0, "")}
        seen_ext = set()
        for fr in self.files:
            s["unpacked"] += fr.size
            key = (fr.extent_offset, fr.extent_size)
            if key not in seen_ext:
                seen_ext.add(key)
                s["stored"] += fr.extent_size
            c = s["by_codec"][fr.codec]
            c[0] += 1
            c[1] += fr.size
            c[2] += fr.extent_size
            if fr.codec == F.Codec.ZSTD and fr.size > s["largest_zstd"][0]:
                s["largest_zstd"] = (fr.size, safe_name(fr.name))
        return s


def safe_name(raw: bytes) -> str:
    """Nombre de nodo apto como componente de ruta (nunca '..', '/', '\\', etc.)."""
    n = raw.decode("utf-8", errors="replace")
    bad = '<>:"/\\|?*\0'
    n = "".join("_" if ch in bad or ord(ch) < 32 else ch for ch in n)
    if n in ("", ".", ".."):
        n = "_" + n
    return n
