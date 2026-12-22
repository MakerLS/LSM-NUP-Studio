"""Juegos de Switch 1 de mentira para las pruebas: claves inventadas, NCAs cifrados de verdad (XTS + CTR),
CNMT, tickets, NSP, XCI, NCZ (como nsz) y una actualización con BKTR. Nada de esto es de Nintendo."""
from __future__ import annotations

import os
import struct

import zstandard

from nupstudio.core.nx1.crypto import ctr_crypt, ecb_encrypt, xts_encrypt
from nupstudio.core.nx2flow import write_romfs

RNG = __import__("random").Random(1234)


def rnd(n: int) -> bytes:
    return bytes(RNG.getrandbits(8) for _ in range(n))


class FakeKeys:
    def __init__(self):
        self.header_key = rnd(16) + rnd(16)
        self.kaek = {g: rnd(16) for g in range(6)}
        self.titlekek = {g: rnd(16) for g in range(6)}

    def write(self, site: str, extra: str = ""):
        d = os.path.join(site, "KEYS")
        os.makedirs(d, exist_ok=True)
        lines = [f"header_key = {self.header_key.hex()}"]
        lines += [f"key_area_key_application_{g:02x} = {k.hex()}" for g, k in self.kaek.items()]
        lines += [f"titlekek_{g:02x} = {k.hex()}" for g, k in self.titlekek.items()]
        with open(os.path.join(d, "prod.keys"), "w") as fh:
            fh.write("\n".join(lines) + "\n" + extra)


# ------------------------------------------------------------------------------ piezas sin cifrar
def pfs0(files: dict[str, bytes]) -> bytes:
    names = b""
    table = b""
    data = b""
    for name, blob in files.items():
        table += struct.pack("<QQII", len(data), len(blob), len(names), 0)
        names += name.encode() + b"\0"
        data += blob
    names += b"\0" * ((-len(names) - 0x10 - len(table)) % 0x20)
    return b"PFS0" + struct.pack("<III", len(files), len(names), 0) + table + names + data


def hfs0(files: dict[str, bytes]) -> bytes:
    names = b""
    table = b""
    data = b""
    for name, blob in files.items():
        table += struct.pack("<QQIIQ", len(data), len(blob), len(names), 0x200, 0) + bytes(0x20)
        names += name.encode() + b"\0"
        data += blob
    return b"HFS0" + struct.pack("<III", len(files), len(names), 0) + table + names + data


def romfs(tmp: str, files: dict[str, bytes]) -> bytes:
    src = {}
    os.makedirs(tmp, exist_ok=True)
    for i, (path, blob) in enumerate(files.items()):
        p = os.path.join(tmp, f"f{i}")
        with open(p, "wb") as fh:
            fh.write(blob)
        src[path] = (len(blob), p)
    out = os.path.join(tmp, "romfs.bin")
    write_romfs(out, src)
    with open(out, "rb") as fh:
        return fh.read()


def cnmt(tid: int, ver: int, typ: int, related: int, recs: list[tuple[bytes, int]]) -> bytes:
    ext = struct.pack("<QI", related, 0).ljust(0x10, b"\0")
    head = struct.pack("<QIBBHHH", tid, ver, typ, 0, len(ext), len(recs), 0).ljust(0x20, b"\0")
    body = b"".join(bytes(0x20) + cid + (100).to_bytes(6, "little") + bytes([ctype, 0]) for cid, ctype in recs)
    return head + ext + body


def ticket(keys: FakeKeys, rights: bytes, title_key: bytes, gen: int) -> bytes:
    body = bytearray(0x2C0)
    body[0x40:0x50] = ecb_encrypt(keys.titlekek[gen], title_key)
    body[0x141] = 0                              # común
    body[0x160:0x170] = rights
    return struct.pack("<I", 0x10004) + bytes(0x13C) + bytes(body)


# ------------------------------------------------------------------------------ NCA
class Sec:
    def __init__(self, kind: str, data: bytes, **kw):
        self.kind, self.data, self.kw = kind, data, kw


def nca(keys: FakeKeys, content_type: int, title_id: int, sections: list[Sec], gen: int = 2,
        rights: bytes | None = None, title_key: bytes | None = None) -> bytes:
    area = [rnd(16) for _ in range(4)]
    ctr_key = title_key if rights else area[2]
    hdr = bytearray(0xC00)
    hdr[0:0x200] = rnd(0x200)
    hdr[0x200:0x204] = b"NCA3"
    struct.pack_into("<BBBBQQ", hdr, 0x204, 0, content_type, 0 if gen < 2 else 2, 0, 0, title_id)
    hdr[0x220] = gen + 1 if gen else 0
    if rights:
        hdr[0x230:0x240] = rights
    hdr[0x300:0x340] = b"".join(ecb_encrypt(keys.kaek[gen], k) for k in area)
    body = bytearray()
    at = 0xC00
    for i, s in enumerate(sections):
        fsh = bytearray(0x200)
        struct.pack_into("<H", fsh, 0, 2)
        prefix = rnd(8)
        fsh[0x140:0x148] = prefix[::-1]
        if s.kind == "pfs0":
            fsh[2], fsh[3], fsh[4] = 1, 2, 3
            struct.pack_into("<IIQQQQ", fsh, 0x8 + 0x20, 0x1000, 2, 0, 0, 0, len(s.data))
            plain = s.data
        elif s.kind == "romfs":
            fsh[2], fsh[3], fsh[4] = 0, 3, 3
            fsh[0x8:0xC] = b"IVFC"
            struct.pack_into("<III", fsh, 0xC, 0x20000, 0x20, 7)
            struct.pack_into("<QQI", fsh, 0x8 + 0x10 + 5 * 0x18, 0, len(s.data), 14)
            plain = s.data
        else:
            raise ValueError(s.kind)
        pad = plain + bytes((-len(plain)) % 0x200)
        enc = ctr_crypt(ctr_key, prefix, at, pad)
        start, end = at // 0x200, (at + len(pad)) // 0x200
        struct.pack_into("<II", hdr, 0x240 + i * 0x10, start, end)
        hdr[0x400 + i * 0x200:0x600 + i * 0x200] = fsh
        body += enc
        at += len(pad)
    struct.pack_into("<Q", hdr, 0x208, at)
    return xts_encrypt(keys.header_key, bytes(hdr), 0) + bytes(body)


def bktr_nca(keys: FakeKeys, title_id: int, exefs: bytes, new_rom: bytes, base_rom: bytes,
             shared: tuple[int, int, int], gen: int = 2) -> bytes:
    """Update: exefs normal + RomFS BKTR. shared = (offset virtual, offset en la base, tamaño) que se lee
    del juego base; el resto, de la update (con dos subsecciones de contador distinto)."""
    area = [rnd(16) for _ in range(4)]
    key = area[2]
    hdr = bytearray(0xC00)
    hdr[0:0x200] = rnd(0x200)
    hdr[0x200:0x204] = b"NCA3"
    struct.pack_into("<BBBBQQ", hdr, 0x204, 0, 0, 2, 0, 0, title_id)
    hdr[0x220] = gen + 1
    hdr[0x300:0x340] = b"".join(ecb_encrypt(keys.kaek[gen], k) for k in area)
    body = bytearray()
    at = 0xC00
    # 0: exefs
    p0 = rnd(8)
    fsh0 = bytearray(0x200)
    fsh0[2], fsh0[3], fsh0[4] = 1, 2, 3
    struct.pack_into("<IIQQQQ", fsh0, 0x8 + 0x20, 0x1000, 2, 0, 0, 0, len(exefs))
    fsh0[0x140:0x148] = p0[::-1]
    pad = exefs + bytes((-len(exefs)) % 0x200)
    body += ctr_crypt(key, p0, at, pad)
    struct.pack_into("<II", hdr, 0x240, at // 0x200, (at + len(pad)) // 0x200)
    hdr[0x400:0x600] = fsh0
    at += len(pad)
    # 1: romfs BKTR. Datos físicos = la imagen nueva entera (lo «compartido» se lee de la base).
    v, b, n = shared
    assert new_rom[v:v + n] == base_rom[b:b + n]
    p1 = rnd(8)
    sec_off = at
    phys = new_rom + bytes((-len(new_rom)) % 0x10)
    split = (len(phys) // 2) & ~0xF
    ctrs = (5, 9)
    enc = bytearray()
    for (lo, hi), c in zip(((0, split), (split, len(phys))), ctrs):
        pref = p1[:4] + c.to_bytes(4, "big")
        enc += ctr_crypt(key, pref, sec_off + lo, phys[lo:hi])
    rel_entries = [(0, 0, 1), (v, b, 0), (v + n, v + n, 1)]
    sub_entries = [(0, 0, ctrs[0]), (split, 0, ctrs[1])]

    def tree(entries, fmt, total):
        node = struct.pack("<IIQ", 0, 1, total) + struct.pack("<Q", 0)
        node = node.ljust(0x4000, b"\0")
        bucket = struct.pack("<IIQ", 0, len(entries), total) + b"".join(struct.pack(fmt, *e) for e in entries)
        return node + bucket.ljust(0x4000, b"\0")
    rel = tree(rel_entries, "<QQI", len(new_rom))
    sub = tree(sub_entries, "<QII", len(phys))
    r_off = len(phys)
    s_off = r_off + len(rel)
    tables = rel + sub
    enc += ctr_crypt(key, p1, sec_off + r_off, tables)
    size = len(enc)
    fsh1 = bytearray(0x200)
    fsh1[2], fsh1[3], fsh1[4] = 0, 3, 4
    fsh1[0x8:0xC] = b"IVFC"
    struct.pack_into("<III", fsh1, 0xC, 0x20000, 0x20, 7)
    struct.pack_into("<QQI", fsh1, 0x8 + 0x10 + 5 * 0x18, 0, len(new_rom), 14)
    struct.pack_into("<QQ4sII", fsh1, 0x100, r_off, len(rel), b"BKTR", 1, len(rel_entries))
    struct.pack_into("<QQ4sII", fsh1, 0x120, s_off, len(sub), b"BKTR", 1, len(sub_entries))
    fsh1[0x140:0x148] = p1[::-1]
    pad = bytes(enc) + bytes((-size) % 0x200)
    body += pad
    struct.pack_into("<II", hdr, 0x250, sec_off // 0x200, (sec_off + len(pad)) // 0x200)
    hdr[0x600:0x800] = fsh1
    at += len(pad)
    struct.pack_into("<Q", hdr, 0x208, at)
    return xts_encrypt(keys.header_key, bytes(hdr), 0) + bytes(body)


def to_ncz(keys: FakeKeys, nca_bytes: bytes, block: bool = False) -> bytes:
    """Como nsz: cabecera de 0x4000 tal cual + secciones + zstd del resto descifrado."""
    from nupstudio.core.nx1.crypto import ecb_decrypt, xts_decrypt
    hdr = xts_decrypt(keys.header_key, nca_bytes[:0xC00], 0)
    gen = max(hdr[0x206], hdr[0x220])
    gen = gen - 1 if gen else 0
    key = ecb_decrypt(keys.kaek[gen], hdr[0x320:0x330])
    secs = []
    for i in range(4):
        start, end = struct.unpack_from("<II", hdr, 0x240 + i * 0x10)
        if end > start:
            fsh = hdr[0x400 + i * 0x200:0x600 + i * 0x200]
            secs.append((start * 0x200, (end - start) * 0x200, 3, key, fsh[0x140:0x148][::-1] + bytes(8)))
    plain = bytearray()
    for off, size, _t, k, c in secs:
        lo = max(off, 0x4000)
        if lo < off + size:
            plain += ctr_crypt(k, c[:8], lo, nca_bytes[lo:off + size])
    out = nca_bytes[:0x4000] + b"NCZSECTN" + struct.pack("<Q", len(secs))
    for off, size, t, k, c in secs:
        out += struct.pack("<QQQQ", off, size, t, 0) + k + c
    if not block:
        return out + zstandard.ZstdCompressor(level=3).compress(bytes(plain))
    exp = 16
    bs = 1 << exp
    blocks = [bytes(plain[i:i + bs]) for i in range(0, len(plain), bs)]
    comp = []
    for blk in blocks:
        z = zstandard.ZstdCompressor(level=3).compress(blk)
        comp.append(z if len(z) < len(blk) else blk)
    head = b"NCZBLOCK" + struct.pack("<BBBBIQ", 2, 1, 0, exp, len(blocks), len(plain))
    head += struct.pack(f"<{len(comp)}I", *(len(c) for c in comp))
    return out + head + b"".join(comp)


def xci(files: dict[str, bytes]) -> bytes:
    secure = hfs0(files)
    root = hfs0({"update": hfs0({}), "normal": hfs0({}), "secure": secure})
    head = bytearray(0x200)
    head[0x100:0x104] = b"HEAD"
    struct.pack_into("<QQ", head, 0x130, 0x200, 0x200)
    return bytes(head) + root
