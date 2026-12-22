"""Escritor NUP v1: un solo motor para «empaquetar carpeta» y «recomprimir NUP».

- Una pasada por archivo: se comprime mientras se calcula el SHA-256; si resulta ser
  un duplicado (mismo hash, tamaño y códec) se retrocede y se comparte la extensión.
- Códec por archivo según la Policy (RAW / Zstd / LZ4B), con vuelta a RAW si no ahorra.
- Escribe a «salida.nup.tmp» y renombra al final: cancelar o fallar no deja basura.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import os
import struct
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from ..i18n import tr
from . import format as F
from .meta import build_meta
from .policy import Policy

try:
    import zstandard
except ImportError:  # pragma: no cover
    zstandard = None
try:
    import lz4.block as lz4block
except ImportError:  # pragma: no cover
    lz4block = None

CHUNK = 4 << 20
ZSTD_ONESHOT_MAX = 256 << 20


class Cancelled(Exception):
    pass


PREFETCH_MAX = 4 << 20        # archivos de hasta 4 MiB se leen por adelantado
PREFETCH_WINDOW = 64         # cuántos archivos por delante (máx. ~256 MiB en memoria)
PREFETCH_WORKERS = 8


# --- Modelo de entrada --------------------------------------------------------
@dataclass
class SrcFile:
    name: bytes
    size: int
    opener: Callable[[], Iterator[bytes]]   # re-iterable: se puede llamar varias veces
    exefs: bool = False


@dataclass
class SrcDir:
    name: bytes
    children: list = field(default_factory=list)  # SrcDir | SrcFile, ordenados


@dataclass
class PackageInput:
    kind: int
    title_id: int
    version: int
    flags: int
    root: SrcDir
    meta: F.Meta = field(default_factory=F.Meta)
    label: str = ""


def sort_children(d: SrcDir) -> None:
    d.children.sort(key=lambda c: c.name)  # orden bytewise UTF-8 (SPEC §3.3)
    for c in d.children:
        if isinstance(c, SrcDir):
            sort_children(c)


# --- Progreso -------------------------------------------------------------------
@dataclass
class Progress:
    total: int
    done: int = 0
    written: int = 0
    current: str = ""
    started: float = field(default_factory=time.monotonic)

    @property
    def speed(self) -> float:
        dt = max(1e-3, time.monotonic() - self.started)
        return self.done / dt

    @property
    def eta(self) -> float:
        s = self.speed
        return (self.total - self.done) / s if s > 0 else 0.0


def phased(progress, phase: str):
    """Envuelve un callback de progreso para que indique la FASE en curso
    («Extrayendo carpeta», «Creando NUP [RAW]»…): emite (hecho, total, archivo, fase).
    Si ya llega con fase (llamada anidada), se respeta la más concreta."""
    if progress is None:
        return None

    def cb(p):
        if isinstance(p, tuple):
            if len(p) >= 4:
                progress(p)
                return
            done, total, cur = p[0], p[1], (p[2] if len(p) > 2 else "")
        else:
            done, total, cur = p.done, p.total, p.current
        progress((done, total, cur, phase))
    return cb


ProgressCb = Callable[[Progress], None]


# --- Codificadores ----------------------------------------------------------------
class _Out:
    def __init__(self, fh):
        self.fh = fh

    def tell(self) -> int:
        return self.fh.tell()

    def write(self, b: bytes) -> None:
        self.fh.write(b)

    def rewind(self, pos: int) -> None:
        self.fh.seek(pos)
        self.fh.truncate(pos)


def _hash_and_raw(src: SrcFile, out: _Out, tick) -> tuple[bytes, int]:
    h = hashlib.sha256()
    n = 0
    for c in src.opener():
        h.update(c)
        out.write(c)
        n += len(c)
        tick(len(c))
    if n != src.size:
        raise IOError(f"{src.name!r} " + tr("cambió durante el empaquetado"))
    return h.digest(), n


def _enc_zstd(src: SrcFile, out: _Out, level: int, tick) -> tuple[bytes, int]:
    if zstandard is None:
        raise RuntimeError(tr("Falta el módulo '{name}'", name="zstandard"))
    # Igual que la herramienta oficial: un hilo, tamaño en la cabecera del frame.
    zc = zstandard.ZstdCompressor(level=level, write_content_size=True)
    h = hashlib.sha256()
    if src.size <= ZSTD_ONESHOT_MAX:
        data = b"".join(src.opener())
        h.update(data)
        comp = zc.compress(data)
        out.write(comp)
        tick(len(data))
        return h.digest(), len(comp)
    co = zc.compressobj(size=src.size)  # el frame DEBE llevar el tamaño (SPEC §4.1)
    stored = 0
    for c in src.opener():
        h.update(c)
        piece = co.compress(c)
        if piece:
            out.write(piece)
            stored += len(piece)
        tick(len(c))
    piece = co.flush()
    out.write(piece)
    stored += len(piece)
    return h.digest(), stored


def _enc_lz4b(src: SrcFile, out: _Out, level: int, pool: cf.Executor, tick,
              shift: int = F.LZ4B_DEFAULT_SHIFT) -> tuple[bytes, int]:
    if lz4block is None:
        raise RuntimeError(tr("Falta el módulo '{name}'", name="lz4"))
    bs = 1 << shift
    nblocks = -(-src.size // bs)
    table_end = 16 + (nblocks + 1) * 8
    start = out.tell()
    out.write(b"\0" * table_end)
    offsets = [table_end]
    cur = table_end
    h = hashlib.sha256()

    def comp(b: bytes) -> bytes:
        c = lz4block.compress(b, mode="high_compression", compression=level, store_size=False)
        return c if len(c) < len(b) else b

    pending = bytearray()

    def flush_blocks(final: bool) -> None:
        nonlocal cur                  # (pending es un bytearray: se modifica, no se reasigna)
        blocks = []
        while len(pending) >= bs or (final and pending):
            blocks.append(bytes(pending[:bs]))
            del pending[:bs]
        for p in pool.map(comp, blocks):
            out.write(p)
            cur += len(p)
            offsets.append(cur)

    for c in src.opener():
        h.update(c)
        pending += c
        tick(len(c))
        if len(pending) >= 64 * bs:
            flush_blocks(False)
    flush_blocks(True)
    if len(offsets) != nblocks + 1:
        raise IOError(f"{src.name!r} " + tr("cambió durante el empaquetado"))
    end = out.tell()
    out.fh.seek(start)
    out.write(F.LZ4B_HEAD.pack(F.LZ4B_MAGIC, shift, nblocks, 0))
    out.write(struct.pack(f"<{nblocks + 1}Q", *offsets))
    out.fh.seek(end)
    return h.digest(), cur


# --- Escritura del contenedor -----------------------------------------------------
@dataclass
class WriteResult:
    path: str
    size: int
    unpacked: int
    counts: dict = field(default_factory=dict)  # códec -> nº archivos
    dedup: int = 0
    seconds: float = 0.0


def write_nup(out_path: str, packages: list[PackageInput], policy: Policy, *,
              progress: ProgressCb | None = None,
              cancelled: Callable[[], bool] | None = None,
              workers: int | None = None,
              overwrite: bool = False) -> WriteResult:
    if not packages:
        raise ValueError(tr("No hay paquetes que escribir"))
    if os.path.exists(out_path) and not overwrite:
        raise FileExistsError(tr("Ya existe: {path}", path=out_path))
    t0 = time.monotonic()
    for p in packages:
        sort_children(p.root)
    # SPEC §3.1.2: sin base, las actualizaciones van marcadas como standalone
    if not any(p.kind == F.Kind.BASE for p in packages):
        for p in packages:
            if p.kind == F.Kind.UPDATE:
                p.flags |= F.PKG_FLAG_STANDALONE_UPDATE

    # 1) Numeración: dirs en preorden, archivos por primera referencia, hijos contiguos
    dirs: list[SrcDir] = []
    dir_first: list[int] = []
    files: list[SrcFile] = []
    children: list[int] = []
    FILE_TAG = 1 << 40
    roots: list[int] = []

    def rec(d: SrcDir) -> int:
        did = len(dirs)
        dirs.append(d)
        dir_first.append(len(children))
        base = len(children)
        children.extend([0] * len(d.children))
        for i, c in enumerate(d.children):
            if isinstance(c, SrcFile):
                children[base + i] = FILE_TAG + len(files)
                files.append(c)
        for i, c in enumerate(d.children):
            if isinstance(c, SrcDir):
                children[base + i] = rec(c)
        return did

    for p in packages:
        roots.append(rec(p.root))

    def has_files(d: SrcDir) -> bool:
        return any(isinstance(c, SrcFile) or has_files(c) for c in d.children)

    pkg_recs = [F.PackageRec(p.title_id, rid, version=p.version, kind=p.kind, flags=p.flags)
                for p, rid in zip(packages, roots)]
    ident = {id(d): i for i, d in enumerate(dirs)}
    for p, r in zip(packages, pkg_recs):
        for c in p.root.children:
            if isinstance(c, SrcDir) and has_files(c):
                if c.name == b"exefs":
                    r.exefs_dir = ident[id(c)]
                elif c.name == b"romfs":
                    r.romfs_dir = ident[id(c)]

    # string pool
    pool: dict[bytes, int] = {}
    pool_size = 0
    for n in [d.name for d in dirs] + [f.name for f in files]:
        if n not in pool:
            pool[n] = pool_size
            pool_size += len(n)

    toc_size = (F.TOC_HEAD_SIZE + len(packages) * F.PKG_SIZE + len(dirs) * F.DIR_SIZE
                + len(files) * F.FILE_SIZE + len(children) * 4 + pool_size)
    blob_offset = F.align(F.HEADER_SIZE + toc_size)

    total = sum(f.size for f in files)
    prog = Progress(total)
    last_emit = [0.0]

    def tick(n: int) -> None:
        prog.done += n
        if cancelled and cancelled():
            raise Cancelled()
        now = time.monotonic()
        if progress and now - last_emit[0] > 0.15:
            last_emit[0] = now
            progress(prog)

    tmp = out_path + ".tmp"
    file_recs: list[F.FileRec] = []
    counts = {0: 0, 1: 0, 2: 0}
    dedup = 0
    seen: dict[tuple[bytes, int, int], tuple[int, int]] = {}
    try:
        with open(tmp, "wb") as fh, cf.ThreadPoolExecutor(max_workers=workers or os.cpu_count() or 4) as pool_ex, \
                cf.ThreadPoolExecutor(max_workers=PREFETCH_WORKERS) as pre_ex:
            out = _Out(fh)
            out.write(b"\0" * blob_offset)
            # Lectura anticipada de los archivos pequeños en paralelo: con miles de archivos lo
            # que frena es abrir cada uno (antivirus, indexador), no la CPU ni el disco.
            small = [i for i, f in enumerate(files) if 0 < f.size <= PREFETCH_MAX]
            ahead: dict[int, cf.Future] = {}
            nxt = 0
            for i, f in enumerate(files):
                while nxt < len(small) and small[nxt] < i + PREFETCH_WINDOW:
                    j = small[nxt]
                    ahead[j] = pre_ex.submit(lambda g=files[j]: b"".join(g.opener()))
                    nxt += 1
                if i in ahead:
                    data = ahead.pop(i).result()
                    f = SrcFile(f.name, f.size, lambda d=data: iter((d,)), f.exefs)
                prog.current = f.name.decode("utf-8", "replace")
                codec = policy.codec_for(f.size, f.exefs)
                if f.size == 0:
                    file_recs.append(F.FileRec(f.name, 0, 0, 0, hashlib.sha256(b"").digest(), 0))
                    counts[0] += 1
                    continue
                pos = F.align(out.tell())
                out.write(b"\0" * (pos - out.tell()))
                if codec == F.Codec.ZSTD:
                    sha, stored = _enc_zstd(f, out, policy.zstd_level, tick)
                elif codec == F.Codec.LZ4B:
                    sha, stored = _enc_lz4b(f, out, policy.lz4_level, pool_ex, tick)
                else:
                    sha, stored = _hash_and_raw(f, out, tick)
                # ¿no compensa? -> RAW
                if codec != F.Codec.RAW and stored >= f.size * (1 - policy.min_saving_pct / 100):
                    out.rewind(pos)
                    prog.done -= f.size
                    sha, stored = _hash_and_raw(f, out, tick)
                    codec = F.Codec.RAW
                key = (sha, f.size, codec)
                if key in seen:  # dedup (SPEC §3.6)
                    out.rewind(pos)
                    pos, stored = seen[key]
                    dedup += 1
                else:
                    seen[key] = (pos, stored)
                file_recs.append(F.FileRec(f.name, f.size, pos, stored, sha, codec))
                counts[codec] += 1
                prog.written = out.tell()

            # 2) bloques de metadatos (alineados a 16)
            for p, r in zip(packages, pkg_recs):
                blk = build_meta(p.meta)
                if blk:
                    pos = F.align(out.tell())
                    out.write(b"\0" * (pos - out.tell()))
                    out.write(blk)
                    r.meta_offset, r.meta_size = pos, len(blk)
            file_size = out.tell()

            # 3) TOC
            toc = bytearray()
            toc += F.TOC_HEAD.pack(F.TOC_MAGIC, len(packages), len(dirs), len(files), 0, 0, 0)
            for r in pkg_recs:
                toc += r.pack()
            for d, first in zip(dirs, dir_first):
                toc += F.DIR.pack(pool[d.name], len(d.name), first, len(d.children), 0)
            for r in file_recs:
                toc += F.FILE.pack(pool[r.name], len(r.name), r.size, r.extent_offset,
                                   r.extent_size, r.sha256, r.codec, 0, 0, b"\0" * 12)
            nd = len(dirs)
            for c in children:
                toc += struct.pack("<I", nd + (c - FILE_TAG) if c >= FILE_TAG else c)
            pool_off = len(toc)
            pb = bytearray(pool_size)
            for n, o in pool.items():
                pb[o:o + len(n)] = n
            toc += pb
            F.TOC_HEAD.pack_into(toc, 0, F.TOC_MAGIC, len(packages), len(dirs), len(files),
                                 pool_off, pool_size, 0)
            assert len(toc) == toc_size
            uh = hashlib.sha256()
            for r in pkg_recs:
                uh.update(struct.pack("<QIB", r.title_id, r.version, r.kind))
            sb = F.SUPER.pack(F.MAGIC, F.HEADER_SIZE, 1, F.HEADER_SIZE, toc_size,
                              hashlib.sha256(toc).digest(), blob_offset, file_size,
                              len(packages), 0, uh.digest()[:16], b"\0" * 32)
            fh.seek(0)
            fh.write(sb)
            fh.write(toc)
            fh.truncate(file_size)
        if progress:
            prog.done = prog.total
            progress(prog)
        os.replace(tmp, out_path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return WriteResult(out_path, file_size, total, counts, dedup, time.monotonic() - t0)
