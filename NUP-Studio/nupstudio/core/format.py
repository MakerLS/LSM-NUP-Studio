"""Constantes y estructuras binarias del formato NUP v1.

Referencia: SPEC.md de a55uka/nup (v1.0-draft) + extensión codec 2 (LZ4B)
documentada por Olmectron/nx2-flow (docs/nup-lz4b.md).
Todos los enteros son little-endian.
"""
from __future__ import annotations

from ..i18n import N_
import struct
from dataclasses import dataclass, field
from enum import IntEnum

MAGIC = b"NUP\x01"
TOC_MAGIC = b"TOC\x01"
HEADER_SIZE = 0x80
PKG_SIZE = 0x40
DIR_SIZE = 0x18
FILE_SIZE = 0x50
TOC_HEAD_SIZE = 0x30
EXTENT_ALIGN = 16
NO_DIR = 0xFFFFFFFF

PKG_FLAG_STANDALONE_UPDATE = 0x01

# Superblock: magic, header_size, header_version, toc_offset, toc_size, toc_sha256,
#             blob_offset, file_size, package_count, flags, uuid, reserved
SUPER = struct.Struct("<4sHHQQ32sQQII16s32s")
TOC_HEAD = struct.Struct("<4sIQQQQQ")
PKG = struct.Struct("<QIIIIBBHIQI20s")
DIR = struct.Struct("<IIIIQ")
FILE = struct.Struct("<IIQQQ32sBBH12s")
TLV_HEAD = struct.Struct("<HHI")

assert SUPER.size == HEADER_SIZE and TOC_HEAD.size == TOC_HEAD_SIZE
assert PKG.size == PKG_SIZE and DIR.size == DIR_SIZE and FILE.size == FILE_SIZE

# --- LZ4B (codec 2) ---------------------------------------------------------
LZ4B_MAGIC = b"LZ4B"
LZ4B_HEAD = struct.Struct("<4sIII")  # magic, block_shift, num_blocks, flags
LZ4B_DEFAULT_SHIFT = 16              # bloques de 64 KiB


class Codec(IntEnum):
    RAW = 0
    ZSTD = 1
    LZ4B = 2


class Kind(IntEnum):
    BASE = 0
    UPDATE = 1
    ADDON = 2
    ADDON_UPDATE = 3
    SYSTEM = 4


KIND_LABEL = {
    Kind.BASE: N_("Base"),
    Kind.UPDATE: N_("Actualización"),
    Kind.ADDON: N_("DLC"),
    Kind.ADDON_UPDATE: N_("Act. DLC"),
    Kind.SYSTEM: N_("Sistema"),
}


class Tlv(IntEnum):
    NPDM = 0x0001
    NACP = 0x0002
    ICON = 0x0003
    DISPLAY_VERSION = 0x0004
    TITLE_NAME = 0x0005
    PUBLISHER = 0x0006
    BUILD_ID = 0x0007
    SOURCE_DUMP = 0x0008
    LOCALIZED_TITLES = 0x0009
    LOCALIZED_ICONS = 0x000A


def align(v: int, a: int = EXTENT_ALIGN) -> int:
    return (v + a - 1) & ~(a - 1)


def version_text(v: int) -> str:
    """Versión NCM (u32, opaca según la SPEC) en texto legible.

    Las versiones NCM suelen ser múltiplos de 0x10000 (65536 = parche nº1); se
    muestra el número bruto y esa lectura. La versión "bonita" real va en el TLV 0x0004.
    """
    if v % 0x10000 == 0:
        return f"{v} (v{v >> 16})"
    return f"{v} ({v >> 16}.{(v >> 8) & 0xFF}.{v & 0xFF})"


@dataclass
class PackageRec:
    title_id: int
    root_dir: int
    exefs_dir: int = NO_DIR
    romfs_dir: int = NO_DIR
    version: int = 0
    kind: int = Kind.BASE
    flags: int = 0
    meta_offset: int = 0
    meta_size: int = 0

    def pack(self) -> bytes:
        return PKG.pack(self.title_id, self.root_dir, self.exefs_dir, self.romfs_dir,
                        self.version, self.kind, self.flags, 0, 0,
                        self.meta_offset, self.meta_size, b"\0" * 20)


@dataclass
class DirRec:
    name: bytes
    first_child: int = 0
    child_count: int = 0


@dataclass
class FileRec:
    name: bytes
    size: int = 0
    extent_offset: int = 0
    extent_size: int = 0
    sha256: bytes = b"\0" * 32
    codec: int = Codec.RAW
    codec_flags: int = 0


@dataclass
class Meta:
    """Bloque de metadatos (TLV) de un paquete, decodificado."""
    npdm: bytes | None = None
    nacp: bytes | None = None
    icon: bytes | None = None
    display_version: str | None = None
    title: str | None = None
    publisher: str | None = None
    build_id: bytes | None = None
    source_dump: str | None = None
    titles: dict[str, str] = field(default_factory=dict)
    icons: dict[str, bytes] = field(default_factory=dict)
    unknown: list[tuple[int, bytes]] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not any([self.npdm, self.nacp, self.icon, self.display_version, self.title,
                        self.publisher, self.build_id, self.source_dump, self.titles,
                        self.icons, self.unknown])
