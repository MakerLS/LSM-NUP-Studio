"""NCA: cabecera (AES-XTS), claves (key area o title key), secciones AES-CTR, ExeFS (PFS0), RomFS (IVFC) y
RomFS de una actualización (BKTR: lo que cambia está en la update y el resto se lee del juego base)."""
from __future__ import annotations

import bisect
import struct
from dataclasses import dataclass

from ...i18n import tr
from . import Nx1Error
from .crypto import ctr_crypt, ecb_decrypt, xts_decrypt
from .fs import Source, parse_pfs0, romfs_files
from .keys import Keys

PROGRAM, META, CONTROL, MANUAL, DATA, PUBLIC_DATA = range(6)
CRYPT_NONE, CRYPT_XTS, CRYPT_CTR, CRYPT_BKTR = 1, 2, 3, 4
CHUNK = 4 << 20


def generation(crypto_type: int, crypto_type2: int) -> int:
    g = max(crypto_type, crypto_type2)
    return g - 1 if g > 0 else 0


@dataclass
class _Bucket:
    entries: list           # tuplas, ordenadas por su primer campo
    starts: list            # el primer campo de cada una (para bisect)


def _bucket_tree(data: bytes, entry_size: int, fmt: str) -> list[tuple]:
    """Tabla de un BucketTree (nodo de 0x4000 con los cubos detrás). Todas sus entradas, en orden."""
    if len(data) < 0x10:
        return []
    _idx, count, _end = struct.unpack_from("<IIQ", data, 0)
    out = []
    for b in range(count):
        at = 0x4000 * (b + 1)
        if at + 0x10 > len(data):
            break
        _bi, n, _bend = struct.unpack_from("<IIQ", data, at)
        for i in range(n):
            out.append(struct.unpack_from(fmt, data, at + 0x10 + i * entry_size))
    return out


class _Compressed:
    """CompressedStorage: una tabla (BucketTree) de trozos, cada uno sin comprimir, a ceros o en LZ4 (bloque)."""
    NONE, ZEROS, LZ4 = 0, 1, 3

    def __init__(self, below, table_off: int, table_size: int, _count: int):
        self.below = below
        data = below(table_off, table_size)
        ents = _bucket_tree(data, 0x18, "<qqBbHI")           # (virtual, física, tipo, nivel, -, tamaño físico)
        if not ents:
            raise Nx1Error(tr("Tabla de compresión del NCA dañada"))
        self.entries = ents
        self.starts = [e[0] for e in ents]
        self.vsize = struct.unpack_from("<Q", data, 8)[0]
        self._cache: dict[int, bytes] = {}

    def _block(self, i: int) -> bytes:
        b = self._cache.get(i)
        if b is None:
            import lz4.block
            v, p, typ, _lvl, _pad, psize = self.entries[i]
            vlen = (self.starts[i + 1] if i + 1 < len(self.starts) else self.vsize) - v
            b = lz4.block.decompress(self.below(p, psize), uncompressed_size=vlen)
            if len(self._cache) > 32:
                self._cache.clear()
            self._cache[i] = b
        return b

    def read(self, at: int, n: int) -> bytes:
        out = bytearray()
        n = max(0, min(n, self.vsize - at))
        while n > 0:
            i = bisect.bisect_right(self.starts, at) - 1
            if i < 0:
                raise Nx1Error(tr("Tabla de compresión del NCA dañada"))
            v, p, typ, _lvl, _pad, _psize = self.entries[i]
            end = self.starts[i + 1] if i + 1 < len(self.starts) else self.vsize
            k = min(n, end - at)
            if typ == self.NONE:
                out += self.below(p + (at - v), k)
            elif typ == self.ZEROS:
                out += bytes(k)
            elif typ == self.LZ4:
                out += self._block(i)[at - v:at - v + k]
            else:
                raise Nx1Error(tr("Tipo de compresión de NCA no admitido ({n})", n=typ))
            at += k
            n -= k
        return bytes(out)


class Section:
    def __init__(self, nca: "Nca", idx: int, offset: int, size: int, header: bytes):
        self.nca, self.idx, self.offset, self.size, self.header = nca, idx, offset, size, header
        self.partition = header[2]               # 0 RomFS, 1 PFS0
        self.hash_type = header[3]               # 2 SHA-256 (PFS0), 3 IVFC (RomFS)
        crypt = header[4]
        self.crypt = {5: CRYPT_CTR, 6: CRYPT_BKTR}.get(crypt, crypt)   # variantes «skip layer hash»
        self.prefix = header[0x140:0x148][::-1]
        sp_off, sp_size, sp_magic, _v, sp_count = struct.unpack_from("<QQ4sII", header, 0x148)
        self.unsupported = (tr("NCA con almacenamiento disperso: todavía no se puede convertir")
                            if sp_magic == b"BKTR" and sp_count else None)
        c_off, c_size, c_magic, _cv, c_count = struct.unpack_from("<QQ4sII", header, 0x178)
        self.compression = (c_off, c_size, c_count) if c_magic == b"BKTR" and c_count else None
        self._patch = None

    # -- lectura descifrada (espacio de la sección)
    def read(self, at: int, n: int) -> bytes:
        if self.unsupported:
            raise Nx1Error(self.unsupported)
        raw = self.nca.src.read(self.offset + at, n)
        if self.crypt == CRYPT_NONE:
            return raw
        if self.crypt in (CRYPT_CTR, CRYPT_BKTR):
            return ctr_crypt(self.nca.key(), self.prefix, self.offset + at, raw)
        raise Nx1Error(tr("Tipo de cifrado de NCA no admitido ({n})", n=self.crypt))

    # -- ExeFS / PFS0
    def pfs0(self):
        """[(nombre, offset en la sección, tamaño)]."""
        pfs_off, pfs_size = struct.unpack_from("<QQ", self.header, 0x8 + 0x38)
        ents = parse_pfs0(lambda at, n: self.read(pfs_off + at, n), pfs_size)
        return [(e.name, pfs_off + e.offset, e.size) for e in ents]

    # -- RomFS
    def _romfs_level(self) -> tuple[int, int]:
        if self.header[0x8:0xC] != b"IVFC":
            raise Nx1Error(tr("La sección no es un RomFS"))
        levels = struct.unpack_from("<I", self.header, 0x8 + 0xC)[0]
        i = max(0, min(levels - 2, 5))
        off, size = struct.unpack_from("<QQ", self.header, 0x8 + 0x10 + i * 0x18)
        return off, size

    def romfs_reader(self, base: "Section | None" = None):
        """read(at, n) sobre la imagen RomFS. Si es de una update (BKTR) hace falta la RomFS del juego base.
        Capas, de abajo arriba: descifrado -> (update) parche sobre el juego base -> datos del IVFC -> (si lo hay)
        almacenamiento comprimido en LZ4, cuya tabla está al final de esos datos -> la imagen RomFS."""
        off, _size = self._romfs_level()
        if self.crypt == CRYPT_BKTR:
            if base is None:
                raise Nx1Error(tr("La actualización necesita su juego base para reconstruir el RomFS"))
            below = self._patched(base)
        else:
            below = self.read

        def level(at, n):                               # los datos del IVFC (el último nivel)
            return below(off + at, n)
        if self.compression:                            # encima, el almacenamiento comprimido (tabla en ese nivel)
            return _Compressed(level, *self.compression).read
        return level

    # -- BKTR
    def _patched(self, base: "Section"):
        if self._patch is None:
            r_off, r_size, r_magic = struct.unpack_from("<QQ4s", self.header, 0x100)
            s_off, s_size, s_magic = struct.unpack_from("<QQ4s", self.header, 0x120)
            if r_magic != b"BKTR" or s_magic != b"BKTR":
                raise Nx1Error(tr("La actualización tiene un RomFS dañado (BKTR)"))
            rel = _bucket_tree(self.read(r_off, r_size), 0x14, "<QQI")             # (virtual, física, ¿update?)
            sub = _bucket_tree(self.read(s_off, s_size), 0x10, "<QII")             # (física, -, contador)
            vsize = struct.unpack_from("<Q", self.read(r_off, 0x10), 8)[0]
            self._patch = (_Bucket(rel, [e[0] for e in rel]), _Bucket(sub, [e[0] for e in sub]), vsize, r_off)
        rel, sub, vsize, tables_at = self._patch

        def phys(at: int, n: int) -> bytes:                       # datos de la update (AES-CTR por subsecciones)
            out = bytearray()
            while n > 0:
                j = bisect.bisect_right(sub.starts, at) - 1
                if j < 0:
                    raise Nx1Error(tr("La actualización tiene un RomFS dañado (BKTR)"))
                end = sub.starts[j + 1] if j + 1 < len(sub.starts) else tables_at
                k = min(n, end - at) if end > at else n
                raw = self.nca.src.read(self.offset + at, k)
                prefix = self.prefix[:4] + sub.entries[j][2].to_bytes(4, "big")
                out += ctr_crypt(self.nca.key(), prefix, self.offset + at, raw)
                at += k
                n -= k
            return bytes(out)

        def vread(at: int, n: int) -> bytes:
            out = bytearray()
            n = max(0, min(n, vsize - at))
            while n > 0:
                i = bisect.bisect_right(rel.starts, at) - 1
                if i < 0:
                    raise Nx1Error(tr("La actualización tiene un RomFS dañado (BKTR)"))
                v, p, is_patch = rel.entries[i]
                end = rel.starts[i + 1] if i + 1 < len(rel.starts) else vsize
                k = min(n, end - at)
                src = p + (at - v)
                out += phys(src, k) if is_patch else base.read(src, k)
                at += k
                n -= k
            return bytes(out)
        return vread


class Nca:
    def __init__(self, src: Source, keys: Keys, name: str = "", titlekeys: dict | None = None):
        self.src, self.keys, self.name = src, keys, name
        self.titlekeys = titlekeys if titlekeys is not None else {}
        enc = src.read(0, 0xC00)
        dec = xts_decrypt(keys.header_key, enc, 0)
        magic = dec[0x200:0x204]
        if magic == b"NCA2":
            dec = dec[:0x400] + b"".join(xts_decrypt(keys.header_key, enc[0x400 + i * 0x200:0x600 + i * 0x200], 0)
                                         for i in range(4))
        elif magic != b"NCA3":
            raise Nx1Error(tr("No se puede leer «{name}»: tu prod.keys no es el de esta consola, está incompleto "
                              "o el archivo está dañado.", name=name))
        self.header = dec
        (self.distribution, self.content_type, ct1, self.kaek_index, self.nca_size,
         self.title_id) = struct.unpack_from("<BBBBQQ", dec, 0x204)
        ct2 = dec[0x220]
        self.gen = generation(ct1, ct2)
        self.rights_id = dec[0x230:0x240]
        self.sections: list[Section] = []
        for i in range(4):
            start, end = struct.unpack_from("<II", dec, 0x240 + i * 0x10)
            if end > start:
                self.sections.append(Section(self, i, start * 0x200, (end - start) * 0x200,
                                             dec[0x400 + i * 0x200:0x600 + i * 0x200]))
        self._key = None

    @property
    def has_rights(self) -> bool:
        return any(self.rights_id)

    def key(self) -> bytes:
        """Clave AES-CTR de las secciones."""
        if self._key is None:
            if self.has_rights:
                enc = self.titlekeys.get(self.rights_id) or self.keys.titlekeys.get(self.rights_id)
                if enc is None:
                    raise Nx1Error(tr("Falta la title key de «{name}» (rights id {rid}): el NSP no trae su ticket. "
                                      "Ponla en KEYS\\title.keys.", name=self.name, rid=self.rights_id.hex()))
                self._key = ecb_decrypt(self.keys.title_kek(self.gen), enc)
            else:
                kak = self.keys.area_key(self.kaek_index, self.gen)
                self._key = ecb_decrypt(kak, self.header[0x300 + 2 * 0x10:0x300 + 3 * 0x10])
        return self._key

    # -- ayudas
    def exefs(self) -> Section | None:
        for s in self.sections:
            if s.partition == 1 and s.crypt != CRYPT_BKTR:
                try:
                    names = {n for n, _o, _s in s.pfs0()}
                except Nx1Error:
                    continue
                if "main.npdm" in names or "main" in names:
                    return s
        return None

    def romfs(self) -> Section | None:
        return next((s for s in self.sections if s.partition == 0 and s.header[0x8:0xC] == b"IVFC"), None)

    def first_pfs0(self) -> Section | None:
        return next((s for s in self.sections if s.partition == 1), None)


def list_romfs(read) -> list:
    return romfs_files(read)


def copy_out(read, offset: int, size: int, fo, progress=None, cancelled=None) -> int:
    """Copia [offset, offset+size) de read() a fo, en trozos. Devuelve los bytes escritos."""
    done = 0
    while done < size:
        if cancelled and cancelled():
            from ..writer import Cancelled
            raise Cancelled()
        n = min(CHUNK, size - done)
        fo.write(read(offset + done, n))
        done += n
        if progress:
            progress(n)
    return done
