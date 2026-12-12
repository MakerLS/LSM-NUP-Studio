"""Bloque de metadatos por paquete (lista TLV, SPEC §5)."""
from __future__ import annotations

import struct

from .format import TLV_HEAD, Meta, Tlv


def _dec(b: bytes) -> str:
    return b.decode("utf-8", errors="replace")


def _parse_localized(payload: bytes) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    pos = 0
    while pos < len(payload):
        ln = payload[pos]
        pos += 1
        lang = _dec(payload[pos:pos + ln]).lower()
        pos += ln
        if pos + 4 > len(payload):
            break
        (dl,) = struct.unpack_from("<I", payload, pos)
        pos += 4
        out.append((lang, payload[pos:pos + dl]))
        pos += dl
    return out


def _build_localized(items: dict[str, bytes]) -> bytes:
    out = bytearray()
    for lang, data in sorted(items.items()):
        lb = lang.lower().encode("utf-8")
        if not lb:
            continue
        out += bytes([len(lb)]) + lb + struct.pack("<I", len(data)) + data
    return bytes(out)


def parse_meta(block: bytes) -> Meta:
    m = Meta()
    pos = 0
    while pos + TLV_HEAD.size <= len(block):
        t, _res, size = TLV_HEAD.unpack_from(block, pos)
        pos += TLV_HEAD.size
        if pos + size > len(block):
            break
        p = block[pos:pos + size]
        pos += size
        if t == Tlv.NPDM:
            m.npdm = p
        elif t == Tlv.NACP:
            m.nacp = p
        elif t == Tlv.ICON:
            m.icon = p
        elif t == Tlv.DISPLAY_VERSION:
            m.display_version = _dec(p)
        elif t == Tlv.TITLE_NAME:
            m.title = _dec(p)
        elif t == Tlv.PUBLISHER:
            m.publisher = _dec(p)
        elif t == Tlv.BUILD_ID:
            m.build_id = p
        elif t == Tlv.SOURCE_DUMP:
            m.source_dump = _dec(p)
        elif t == Tlv.LOCALIZED_TITLES:
            m.titles = {k: _dec(v) for k, v in _parse_localized(p)}
        elif t == Tlv.LOCALIZED_ICONS:
            m.icons = dict(_parse_localized(p))
        else:
            m.unknown.append((t, p))
    return m


def build_meta(m: Meta) -> bytes:
    """Serializa en orden de tipo; se omiten los campos vacíos."""
    recs: list[tuple[int, bytes]] = []

    def add(t: int, payload: bytes | None) -> None:
        if payload:
            recs.append((t, payload))

    add(Tlv.NPDM, m.npdm)
    add(Tlv.NACP, m.nacp)
    add(Tlv.ICON, m.icon)
    add(Tlv.DISPLAY_VERSION, m.display_version.encode() if m.display_version else None)
    add(Tlv.TITLE_NAME, m.title.encode() if m.title else None)
    add(Tlv.PUBLISHER, m.publisher.encode() if m.publisher else None)
    add(Tlv.BUILD_ID, m.build_id)
    add(Tlv.SOURCE_DUMP, m.source_dump.encode() if m.source_dump else None)
    if m.titles:
        add(Tlv.LOCALIZED_TITLES, _build_localized({k: v.encode() for k, v in m.titles.items() if v}))
    if m.icons:
        add(Tlv.LOCALIZED_ICONS, _build_localized(m.icons))
    recs.extend(m.unknown)
    out = bytearray()
    for t, p in recs:
        out += TLV_HEAD.pack(t, 0, len(p)) + p
    return bytes(out)


# --- NACP (ApplicationControlProperty) ---------------------------------------
# 16 entradas de 0x300 bytes: nombre (0x200) + editor (0x100). Versión en 0x3060.
NACP_LANGS = ["en-us", "en-gb", "ja", "fr", "de", "es-419", "es", "it", "nl", "fr-ca",
              "pt", "ru", "ko", "zh-hant", "zh-hans", "pt-br"]


def parse_nacp(data: bytes) -> dict:
    """Extrae nombres por idioma, editor y versión visible de un control.nacp."""
    out: dict = {"titles": {}, "publisher": None, "display_version": None}
    if len(data) < 0x3070:
        return out
    for i, lang in enumerate(NACP_LANGS):
        base = i * 0x300
        name = data[base:base + 0x200].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
        pub = data[base + 0x200:base + 0x300].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
        if name:
            out["titles"][lang] = name
        if pub and not out["publisher"]:
            out["publisher"] = pub
    ver = data[0x3060:0x3070].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
    out["display_version"] = ver or None
    return out


def best_title(m: Meta, prefer: str = "es") -> str | None:
    """Elige título: idioma preferido -> prefijo -> en-us -> por defecto."""
    if m.titles:
        prefer = prefer.lower()
        for k in (prefer, prefer.split("-")[0], "en-us", "en"):
            if k in m.titles:
                return m.titles[k]
        for k, v in m.titles.items():
            if k.split("-")[0] == prefer.split("-")[0]:
                return v
    return m.title or (next(iter(m.titles.values())) if m.titles else None)
