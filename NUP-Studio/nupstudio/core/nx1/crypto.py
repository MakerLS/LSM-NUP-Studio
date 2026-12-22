"""AES de la consola: ECB (claves), XTS con «tweak» big-endian (cabeceras NCA) y CTR (secciones)."""
from __future__ import annotations

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def ecb_decrypt(key: bytes, data: bytes) -> bytes:
    d = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    return d.update(data) + d.finalize()


def ecb_encrypt(key: bytes, data: bytes) -> bytes:
    e = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return e.update(data) + e.finalize()


def _xts(key: bytes, data: bytes, sector: int, sector_size: int, encrypt: bool) -> bytes:
    out = bytearray()
    for i in range(0, len(data), sector_size):
        tweak = (sector + i // sector_size).to_bytes(16, "big")      # Nintendo: número de sector big-endian
        c = Cipher(algorithms.AES(key), modes.XTS(tweak))
        op = c.encryptor() if encrypt else c.decryptor()
        out += op.update(data[i:i + sector_size]) + op.finalize()
    return bytes(out)


def xts_decrypt(key: bytes, data: bytes, sector: int = 0, sector_size: int = 0x200) -> bytes:
    return _xts(key, data, sector, sector_size, False)


def xts_encrypt(key: bytes, data: bytes, sector: int = 0, sector_size: int = 0x200) -> bytes:
    return _xts(key, data, sector, sector_size, True)


def ctr_counter(prefix8: bytes, offset: int) -> bytes:
    """Contador de 16 bytes: 8 de la sección + (offset / 16) big-endian."""
    return prefix8 + (offset >> 4).to_bytes(8, "big")


def ctr_crypt(key: bytes, prefix8: bytes, offset: int, data: bytes) -> bytes:
    """Cifra o descifra (es lo mismo) `data`, que empieza en `offset` de la sección (sin alinear: se ajusta)."""
    skip = offset & 0xF
    c = Cipher(algorithms.AES(key), modes.CTR(ctr_counter(prefix8, offset - skip))).decryptor()
    if skip:
        c.update(bytes(skip))
    return c.update(data)
