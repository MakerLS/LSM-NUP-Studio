"""Construye la entrada del escritor desde una carpeta de dump o desde otro NUP."""
from __future__ import annotations

import os
import re
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..i18n import tr
from . import format as F
from .icons import find_icon, find_nacp
from .meta import parse_nacp
from .reader import NupReader
from .writer import PackageInput, SrcDir, SrcFile

ARTIFACTS = {b".listing"}  # SPEC §6.3
_DEC = re.compile(r"^\d+$")
_HEX = re.compile(r"^[0-9a-fA-F]{16}$")
CHUNK = 4 << 20


# --- utilidades de dump -------------------------------------------------------
def npdm_program_id(data: bytes) -> int | None:
    off = data.find(b"ACI0")
    if off < 0 or off + 0x18 > len(data):
        return None
    return struct.unpack_from("<Q", data, off + 0x10)[0]


def read_build_id(exefs: str) -> bytes | None:
    p = os.path.join(exefs, "main")
    if not os.path.isfile(p):
        return None
    with open(p, "rb") as fh:
        head = fh.read(0x60)
    if len(head) == 0x60 and (head[:4] == b"NSO0" or head[0x10:0x14] == b"NRO0"):
        return head[0x40:0x60]
    return None


def nso_missing_bytes(path: str) -> int:
    """Bytes que le faltan a un NSO según su cabecera (FTP en modo texto los recorta)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(0x100)
    except OSError:
        return 0
    if head[:4] != b"NSO0" or len(head) < 0x70:
        return 0
    flags = struct.unpack_from("<I", head, 0x0C)[0]
    need = 0
    for i, off in enumerate((0x10, 0x20, 0x30)):
        foff, _moff, msize = struct.unpack_from("<III", head, off)
        csize = struct.unpack_from("<I", head, 0x60 + 4 * i)[0]
        need = max(need, foff + (csize if flags & (1 << i) else msize))
    return max(0, need - size)


def _file_opener(path: str):
    def gen() -> Iterator[bytes]:
        with open(path, "rb") as fh:
            while True:
                c = fh.read(CHUNK)
                if not c:
                    break
                yield c
    return gen


def _walk(path: str, name: bytes, keep_listings: bool, exefs: bool) -> SrcDir:
    d = SrcDir(name)
    for e in sorted(os.scandir(path), key=lambda e: e.name.encode("utf-8", "surrogateescape")):
        en = e.name.encode("utf-8", "surrogateescape")
        if e.is_dir(follow_symlinks=False):
            d.children.append(_walk(e.path, en, keep_listings, exefs or (name == b"" and en == b"exefs")))
        elif e.is_file() and (keep_listings or en not in ARTIFACTS):
            d.children.append(SrcFile(en, e.stat().st_size, _file_opener(e.path),
                                      exefs=exefs))
    return d


# --- descubrimiento -----------------------------------------------------------
@dataclass
class DumpPackage:
    kind: int
    path: str
    title_id: int = 0
    version: int = 0
    flags: int = 0
    npdm: bytes | None = None
    build_id: bytes | None = None
    size: int = 0
    files: int = 0
    damaged: list[tuple[str, int]] = field(default_factory=list)

    @property
    def label(self) -> str:
        k = tr(F.KIND_LABEL.get(F.Kind(self.kind), "?"))
        if self.kind == F.Kind.UPDATE:
            return f"{k} {F.version_text(self.version)}"
        return k


def _content(d: str) -> bool:
    return os.path.isdir(os.path.join(d, "exefs")) or os.path.isdir(os.path.join(d, "romfs"))


def _stats(d: str) -> tuple[int, int]:
    n = s = 0
    for root, _ds, fs in os.walk(d):
        for f in fs:
            if f == ".listing":
                continue
            n += 1
            try:
                s += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n, s


def _identify(p: DumpPackage) -> None:
    for cand in ("exefs/main.npdm", "main.npdm"):
        q = os.path.join(p.path, cand)
        if os.path.isfile(q):
            with open(q, "rb") as fh:
                p.npdm = fh.read()
            pid = npdm_program_id(p.npdm)
            if pid:
                p.title_id = pid
            break
    exefs = os.path.join(p.path, "exefs")
    p.build_id = read_build_id(exefs)
    if os.path.isdir(exefs):
        for n in sorted(os.listdir(exefs)):
            miss = nso_missing_bytes(os.path.join(exefs, n))
            if miss:
                p.damaged.append((n, miss))
    p.files, p.size = _stats(p.path)


def discover(src: str) -> list[DumpPackage]:
    """base/ + updates/<ver>/ + dlc/<tid>/<idx>/  ó  carpeta con exefs/ romfs/ directamente."""
    out: list[DumpPackage] = []
    base = os.path.join(src, "base")
    upd = os.path.join(src, "updates")
    dlc = os.path.join(src, "dlc")
    has_base = os.path.isdir(base) and _content(base)
    if has_base:
        out.append(DumpPackage(F.Kind.BASE, base))
    elif not os.path.isdir(upd) and _content(src):
        out.append(DumpPackage(F.Kind.BASE, src))
    if os.path.isdir(upd):
        for n in sorted(os.listdir(upd), key=lambda s: int(s) if s.isdigit() else -1):
            p = os.path.join(upd, n)
            if _DEC.match(n) and os.path.isdir(p) and _content(p):
                out.append(DumpPackage(F.Kind.UPDATE, p, version=int(n),
                                       flags=0 if has_base else F.PKG_FLAG_STANDALONE_UPDATE))
    if os.path.isdir(dlc):
        for t in sorted(os.listdir(dlc)):
            td = os.path.join(dlc, t)
            if not (_HEX.match(t) and os.path.isdir(td)):
                continue
            subs = sorted(os.listdir(td))
            if _content(td):
                out.append(DumpPackage(F.Kind.ADDON, td, title_id=int(t, 16)))
            for i in subs:
                cd = os.path.join(td, i)
                if os.path.isdir(cd) and _content(cd):
                    out.append(DumpPackage(F.Kind.ADDON, cd, title_id=int(t, 16)))
    for p in out:
        tid = p.title_id
        _identify(p)
        if p.kind == F.Kind.ADDON and tid:
            p.title_id = tid  # el id del DLC viene de la carpeta
    base_tid = next((p.title_id for p in out if p.kind == F.Kind.BASE), 0)
    for p in out:
        if p.kind == F.Kind.UPDATE and not p.title_id:
            p.title_id = base_tid
    return [p for p in out if p.files]


@dataclass
class AutoMeta:
    title: str | None = None
    publisher: str | None = None
    display_version: str | None = None
    titles: dict[str, str] = field(default_factory=dict)
    icon_path: str | None = None
    nacp: bytes | None = None


def auto_metadata(src: str) -> AutoMeta:
    """Rellena lo que se pueda desde control.nacp e iconos encontrados junto al dump."""
    am = AutoMeta(icon_path=find_icon(src))
    np_ = find_nacp(src)
    if np_:
        with open(np_, "rb") as fh:
            am.nacp = fh.read()
        info = parse_nacp(am.nacp)
        am.titles = info["titles"]
        am.publisher = info["publisher"]
        am.display_version = info["display_version"]
        am.title = info["titles"].get("en-us") or next(iter(info["titles"].values()), None)
    if not am.title:
        am.title = os.path.basename(os.path.normpath(src))
    return am


def build_inputs(pkgs: list[DumpPackage], app_meta: F.Meta, keep_listings: bool = False,
                 source_label: str = "") -> list[PackageInput]:
    res: list[PackageInput] = []
    app_idx = next((i for i, p in enumerate(pkgs) if p.kind == F.Kind.BASE), 0)
    for i, p in enumerate(pkgs):
        root = _walk(p.path, b"", keep_listings, False)
        m = F.Meta(npdm=p.npdm, build_id=p.build_id, source_dump=source_label or None)
        if i == app_idx:
            m.nacp, m.icon = app_meta.nacp, app_meta.icon
            m.title, m.publisher = app_meta.title, app_meta.publisher
            m.display_version = app_meta.display_version
            if app_meta.build_id:                 # Build ID editado (si no, el de exefs/main)
                m.build_id = app_meta.build_id
            m.titles, m.icons = dict(app_meta.titles), dict(app_meta.icons)
        res.append(PackageInput(p.kind, p.title_id, p.version, p.flags, root, m, p.label))
    return res


# --- desde un NUP existente (convertir a LZ4B) -----------------------------------
def inputs_from_nup(r: NupReader) -> list[PackageInput]:
    res = []
    for pkg in r.packages:
        exefs_files = r.dir_file_set(pkg.rec.exefs_dir)

        def build(di: int, name: bytes) -> SrcDir:
            d = SrcDir(name)
            for is_dir, idx in r.node_children(di):
                if is_dir:
                    d.children.append(build(idx, r.dirs[idx].name))
                else:
                    fr = r.files[idx]
                    d.children.append(SrcFile(fr.name, fr.size,
                                              (lambda i=idx: r.iter_file(i, verify=True)),
                                              exefs=idx in exefs_files))
            return d

        root = build(pkg.rec.root_dir, b"")
        res.append(PackageInput(pkg.rec.kind, pkg.rec.title_id, pkg.rec.version, pkg.rec.flags,
                                root, pkg.meta, pkg.kind_label))
    return res
