"""Juego de NX2-Flow «preparado» (0.9.0 y posteriores, LayeredFS de kaiHEN, Switch 2): el código del juego y un
mapa de sus archivos (romfs.map) dentro del NUP, que se queda en la carpeta del juego (game.nup). El módulo
sustituto de NX2-Flow (standin.nso) lee los archivos del NUP mientras se juega: no hay romfs.bin y el juego no
ocupa el doble en la SD.

Igual que RunNupPrepare de NX2-Flow (menu/source/extract.cpp):
  · Lo que el NUP guarda tal cual (RAW) o en bloques LZ4B se lee del NUP donde está.
  · Lo que guarda en Zstandard se escribe otra vez, en bloques LZ4 de 64 KiB, en romfs.extra (por eso aquí se usa
    el NUP RAW o el LZ4B; Zstandard funciona, pero ocupa más).
  · romfs.extra lleva además la cabecera y las tablas de la imagen RomFS.
  · Los DLC van desempaquetados en aoc/<id>/romfs.bin, como en una carpeta normal.
  · El mapa, versión 3: «NXR32MAP», los archivos de la SD (las partes del NUP y luego romfs.extra), sus tramos
    y los bloques de la imagen, más un índice de cada 256 tramos y de cada 256 bloques.
"""
from __future__ import annotations

import os
import struct

from ..i18n import tr
from . import format as F
from .nx2flow import MODULES, game_kind, info_txt, romfs_layout, write_romfs

MAP_FILES_MOST = 8                 # (romfs.inc ROM_FILES_MOST: las partes del NUP y las de romfs.extra)
EXTRA_PART = 0xF0000000            # (las partes de romfs.extra: siempre por debajo de 4 GiB)
PACK_CHUNK = 0x10000               # (bloques de lo que se escribe otra vez)
MAP_PAGE, MAP_PAGES_MOST = 256, 16384
NUP_NAME = "game.nup"


class PrepError(ValueError):
    pass


def _walk(r, di: int, prefix: str = "") -> dict[str, int]:
    out: dict[str, int] = {}
    if di == F.NO_DIR:
        return out
    for is_dir, idx in r.node_children(di):
        if is_dir:
            out.update(_walk(r, idx, prefix + r.dirs[idx].name.decode("utf-8", "surrogateescape") + "/"))
        else:
            out[prefix + r.files[idx].name.decode("utf-8", "surrogateescape")] = idx
    return out


def _read_all(r, idx: int) -> bytes:
    return b"".join(r.iter_file(idx, verify=True))


class _Map:
    def __init__(self, folder: str, card_folder: str):
        self.folder, self.card_folder = folder, card_folder
        self.files: list[str] = []
        self.stretches: list[list[int]] = []      # [en el flujo, tamaño, archivo]
        self.blocks: list[tuple[int, int, int, int]] = []   # (imagen, flujo, guardado, tipo 0 tal cual · 1 ceros · 3 LZ4)
        self.stream = 0
        self.extra = None
        self.extra_parts = 0
        self.in_extra = 0
        self.chunk = bytearray()
        self.chunk_at = 0

    def add_file(self, card_path: str, size: int) -> None:
        if len(card_path) >= 0x300:
            raise PrepError(tr("La ruta en la SD es demasiado larga para el mapa: {path}", path=card_path))
        if len(self.files) + 1 >= MAP_FILES_MOST:
            raise PrepError(tr("El NUP tiene demasiadas partes para el mapa de NX2-Flow (como mucho {n}): usa una "
                               "tarjeta exFAT o la carpeta NX2-Flow normal.", n=MAP_FILES_MOST - 1))
        self.files.append(card_path)
        self.stretches.append([self.stream, size, len(self.files) - 1])
        self.stream += size

    def _extra(self, data: bytes) -> int:
        if not self.extra_parts or self.in_extra + len(data) > EXTRA_PART:
            if self.extra:
                self.extra.close()
            name = "romfs.extra" + (f".{self.extra_parts}" if self.extra_parts else "")
            if len(self.files) >= MAP_FILES_MOST:
                raise PrepError(tr("El NUP y lo que hay que escribir otra vez no caben en el mapa de NX2-Flow: "
                                   "usa el NUP RAW o LZ4B, o la carpeta NX2-Flow normal."))
            self.files.append(f"{self.card_folder}/{name}")
            self.stretches.append([self.stream, 0, len(self.files) - 1])
            self.extra = open(os.path.join(self.folder, name), "wb")
            self.extra_parts += 1
            self.in_extra = 0
        at = self.stream
        if data:
            self.extra.write(data)
        self.stream += len(data)
        self.in_extra += len(data)
        self.stretches[-1][1] += len(data)
        return at

    def plain(self, virt: int, data: bytes) -> None:
        if data:
            self.blocks.append((virt, self._extra(data), min(len(data), 0xFFFFFFFF), 0))

    def _pack(self, virt: int, data: bytes) -> None:
        if not any(data):
            self.blocks.append((virt, 0, 0, 1))
            return
        import lz4.block
        n = len(data)
        try:
            packed = lz4.block.compress(bytes(data), mode="high_compression", store_size=False)
        except Exception:  # noqa: BLE001
            packed = b""
        if packed and len(packed) <= n - n // 16 and \
                lz4.block.decompress(packed, uncompressed_size=n) == bytes(data):
            self.blocks.append((virt, self._extra(packed), len(packed), 3))
        else:
            self.plain(virt, bytes(data))

    def repack(self, virt: int, chunks) -> None:
        """Un archivo en Zstandard: otra vez, en bloques LZ4 de 64 KiB, a romfs.extra."""
        self.chunk_at, self.chunk = virt, bytearray()
        for c in chunks:
            self.chunk += c
            while len(self.chunk) >= PACK_CHUNK:
                self._pack(self.chunk_at, self.chunk[:PACK_CHUNK])
                del self.chunk[:PACK_CHUNK]
                self.chunk_at += PACK_CHUNK
        if self.chunk:
            self._pack(self.chunk_at, self.chunk)
            self.chunk = bytearray()

    def close(self) -> None:
        if self.extra:
            self.extra.close()
            self.extra = None

    def write(self, path: str, image: int) -> None:
        self.blocks.sort(key=lambda b: b[0])
        if len(self.stretches) > MAP_PAGE * MAP_PAGES_MOST or len(self.blocks) > MAP_PAGE * MAP_PAGES_MOST:
            raise PrepError(tr("El RomFS tiene demasiados trozos para NX2-Flow ({n} bloques).", n=len(self.blocks)))
        out = bytearray(b"NXR32MAP")
        out += struct.pack("<IIQII", 3, len(self.stretches), image, len(self.files), len(self.blocks))
        for f in self.files:
            b = f.encode("utf-8")[:0x2FF]
            out += b + bytes(0x300 - len(b))
        out += bytes(64)                                    # (sin claves: un NUP no va cifrado)
        for at, size, idx in self.stretches:
            e = bytearray(48)
            struct.pack_into("<QQQQ", e, 0, at, size, 0, 0)
            e[40], e[41], e[42] = idx, 0, 1
            out += e
        for virt, phys, kept, kind in self.blocks:
            out += struct.pack("<QQIB3x", virt, phys, kept, kind)
        for i in range(0, len(self.stretches), MAP_PAGE):
            out += struct.pack("<Q", self.stretches[i][0])
        for i in range(0, len(self.blocks), MAP_PAGE):
            out += struct.pack("<Q", self.blocks[i][0])
        with open(path, "wb") as fh:
            fh.write(out)


def nup_card_parts(placed: str, card_folder: str) -> list[tuple[str, int]]:
    """Las partes del NUP ya puesto en la carpeta (game.nup o game.nup/00, 01…), con su ruta en la SD."""
    rel = os.path.basename(placed)
    if os.path.isdir(placed):
        names = sorted((n for n in os.listdir(placed) if n.isdigit()), key=int)
        return [(f"{card_folder}/{rel}/{n}", os.path.getsize(os.path.join(placed, n))) for n in names]
    return [(f"{card_folder}/{rel}", os.path.getsize(placed))]


def card_layout(src: str, card_folder: str, name: str = NUP_NAME) -> list[tuple[str, str, int]]:
    """Cómo queda en la SD el NUP src (del PC: archivo, carpeta de partes 00, 01… o Juego.nup.001…) dentro de la
    carpeta del juego: [(parte en el PC, su sitio relativo a la carpeta, tamaño)], en orden."""
    from .parts import find_parts
    parts = find_parts(src)
    if os.path.isdir(src):
        return [(p, f"{name}/{os.path.basename(p)}", os.path.getsize(p)) for p in parts]
    if len(parts) > 1:
        return [(p, name + os.path.splitext(p)[1], os.path.getsize(p)) for p in parts]
    return [(src, name, os.path.getsize(src))]


def build_prepared(folder: str, nups: list, card_folder: str, title_id: int, title: str, publisher: str,
                   version: str, icon: bytes | None, nacp: bytes | None, progress=None, cancelled=None,
                   fat32: bool = False) -> str:
    """Completa folder/ con exefs/, romfs.map, romfs.extra, aoc/, info.txt, icon.jpg y control.nacp.
    nups, en el orden del flujo: cada uno, el NUP ya puesto en folder/ (su ruta), o (el NUP en el PC, [(su ruta en
    la SD, tamaño)…]) si va a ir a la SD aparte. card_folder: la carpeta en la SD («/nx2-flow/games/<nombre>»)."""
    from .reader import NupReader
    from .writer import Cancelled

    def check():
        if cancelled and cancelled():
            raise Cancelled()
    readers, m = [], _Map(folder, card_folder)
    try:
        bases = []
        for item in nups:
            path, cards = (item, nup_card_parts(item, card_folder)) if isinstance(item, str) else item
            r = NupReader(path)
            readers.append(r)
            bases.append(m.stream)
            for card, size in cards:
                m.add_file(card, size)
        # las capas: el juego base y luego sus updates por versión; los DLC aparte
        layers = [(r, b, p) for r, b in zip(readers, bases) for p in r.packages
                  if p.rec.kind in (F.Kind.BASE, F.Kind.UPDATE)]
        layers.sort(key=lambda x: (x[2].rec.kind != F.Kind.BASE, x[2].rec.version))
        if not layers:
            raise PrepError(tr("El NUP no lleva juego base ni update."))
        modules: dict[str, tuple] = {}
        files: dict[str, tuple] = {}
        for r, b, p in layers:
            mods = _walk(r, p.rec.exefs_dir)
            if "main" in mods:
                modules = {n: (r, i) for n, i in mods.items()}
            for path, i in _walk(r, p.rec.romfs_dir).items():
                files[path] = (r, b, i)
        if "main" not in modules:
            raise PrepError(tr("El juego no tiene exefs/main: no se puede hacer la carpeta para NX2-Flow."))
        if not files:
            raise PrepError(tr("El juego no tiene archivos en el RomFS: no hay nada que preparar."))
        main = _read_all(*modules["main"])
        npdm = _read_all(*modules["main.npdm"]) if "main.npdm" in modules else b""
        kind, tid, aspace = game_kind(main, npdm, title_id)
        if kind == 4:
            raise PrepError(tr("Es un juego de 32 bits: NX2-Flow no prepara así estos juegos. Usa la carpeta "
                               "NX2-Flow normal."))
        # exefs/: los módulos tal cual, y un .stub de los que no tiene
        os.makedirs(os.path.join(folder, "exefs"))
        for name, (r, i) in sorted(modules.items()):
            check()
            with open(os.path.join(folder, "exefs", name), "wb") as fh:
                for c in r.iter_file(i, verify=True):
                    fh.write(c)
        for mod in MODULES:
            if mod not in modules:
                open(os.path.join(folder, "exefs", mod + ".stub"), "wb").close()
        # el mapa: la cabecera, cada archivo donde está en el NUP (o escrito otra vez) y las tablas
        head, order, tail, image = romfs_layout({k: (r.files[i].size, (r, b, i)) for k, (r, b, i) in files.items()})
        total, done = sum(s for _x, _o, s in order), 0
        m.plain(0, head)
        at = 0
        for (r, b, i), offset, size in order:
            check()
            if offset > at:
                m.blocks.append((0x200 + at, 0, 0, 1))
            virt, fr = 0x200 + offset, r.files[i]
            if size == 0:
                pass
            elif fr.codec == F.Codec.RAW and fr.extent_size == fr.size:
                m.blocks.append((virt, b + fr.extent_offset, 0, 0))
            elif fr.codec == F.Codec.LZ4B:
                shift, offs = r.lz4b_table(fr)
                bs, got = 1 << shift, 0
                for j in range(len(offs) - 1):
                    a, e = offs[j], offs[j + 1]
                    raw = min(bs, fr.size - got)
                    if e - a == raw:
                        m.blocks.append((virt + got, b + fr.extent_offset + a, 0, 0))
                    else:
                        m.blocks.append((virt + got, b + fr.extent_offset + a, e - a, 3))
                    got += raw
            else:
                m.repack(virt, r.iter_file(i, verify=True))
            at = offset + size
            done += size
            if progress:
                progress((done, total, fr.name.decode("utf-8", "replace")))
        m.plain(0x200 + at, tail)
        m.close()
        m.write(os.path.join(folder, "romfs.map"), image)
        # los DLC: aoc/<id>/romfs.bin, como en la carpeta normal
        for r in readers:
            for p in sorted((p for p in r.packages if p.rec.kind == F.Kind.ADDON), key=lambda p: p.rec.title_id):
                dfiles = {}
                for path, i in _walk(r, p.rec.romfs_dir).items():
                    src = (lambda r=r, i=i: r.iter_file(i, verify=True))
                    src.label = path
                    dfiles[path] = (r.files[i].size, src)
                if dfiles:
                    d = os.path.join(folder, "aoc", f"{p.rec.title_id:016x}")
                    os.makedirs(d)
                    write_romfs(os.path.join(d, "romfs.bin"), dfiles, progress, cancelled, fat32=fat32)
        with open(os.path.join(folder, "info.txt"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(info_txt(tid, kind, title, publisher, version, nacp, aspace))
        if icon:
            with open(os.path.join(folder, "icon.jpg"), "wb") as fh:
                fh.write(icon)
        if nacp:
            with open(os.path.join(folder, "control.nacp"), "wb") as fh:
                fh.write(nacp)
        return folder
    finally:
        m.close()
        for r in readers:
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass
