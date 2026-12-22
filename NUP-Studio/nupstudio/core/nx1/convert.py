"""NSP / NSZ / XCI / XCZ -> carpeta RAW (base/, updates/<versión>/, dlc/<id>/ + control.nacp e icono),
que luego se empaqueta en NUP con el proceso de siempre.

1) scan(): mira los archivos, lee sus metadatos (CNMT) y tickets, y los agrupa por juego (base + la
   actualización más alta + sus DLC), con nombre e icono.
2) to_raw(): descifra y escribe la carpeta RAW de un juego. La actualización se reconstruye entera
   (BKTR sobre el RomFS del juego base), como pide el formato NUP («full RomFS trees»).
"""
from __future__ import annotations

import os
import re
import shutil
import struct
from dataclasses import dataclass, field

from ... import log
from ...i18n import tr
from ..meta import parse_nacp
from . import Nx1Error
from .fs import Source, open_container, romfs_files
from .keys import Keys
from .nca import CONTROL, Nca
from .ncz import is_ncz, to_nca

EXTS = (".nsp", ".nsz", ".xci", ".xcz")
APP, PATCH, ADDON = 0x80, 0x81, 0x82
KIND = {APP: "base", PATCH: "update", ADDON: "dlc"}
DLC_NCA_FILE = ".dlc_nca.txt"          # en la raíz de la carpeta RAW: <id del DLC>=<nombre del NCA de datos>
C_META, C_PROGRAM, C_DATA, C_CONTROL = 0, 1, 2, 3
_SIG = {0x10000: 0x23C, 0x10001: 0x13C, 0x10002: 0x7C, 0x10003: 0x23C, 0x10004: 0x13C, 0x10005: 0x7C}


# ------------------------------------------------------------------------------------------- datos
@dataclass
class NcaRef:
    path: str            # NSP/XCI donde está
    name: str            # «<id>.nca» / «<id>.ncz»
    offset: int
    size: int

    @property
    def ncz(self) -> bool:
        return is_ncz(self.name)


@dataclass
class Content:
    kind: int            # APP / PATCH / ADDON
    title_id: int
    version: int
    app_id: int
    ncas: dict[int, NcaRef] = field(default_factory=dict)      # tipo de contenido -> NCA (id_offset 0)
    path: str = ""


@dataclass
class Game:
    app_id: int
    base: Content | None = None
    patch: Content | None = None
    addons: list[Content] = field(default_factory=list)
    title: str = ""
    publisher: str = ""
    display_version: str = ""
    nacp: bytes | None = None
    icon: bytes | None = None
    problems: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)            # updates viejas, duplicados…
    title_guessed: bool = False                                 # el NACP no traía nombre de verdad
    title_from: str = ""                                        # entonces: «eshop», «file» o «tid»

    @property
    def tid(self) -> str:
        return f"{self.app_id:016X}"

    @property
    def files(self) -> list[str]:
        out = []
        for c in [self.base, self.patch, *self.addons]:
            if c and c.path not in out:
                out.append(c.path)
        return out

    @property
    def ok(self) -> bool:
        return self.base is not None and not self.problems


# ------------------------------------------------------------------------------------------- lectura
class Opener:
    """Abre NCAs (los NCZ se pasan a NCA en work/, una vez) con las title keys de los tickets vistos."""

    def __init__(self, keys: Keys, work: str):
        self.keys, self.work = keys, work
        self.titlekeys: dict[bytes, bytes] = {}
        self._tmp: dict[tuple, str] = {}
        self._srcs: list[Source] = []

    def nca(self, ref: NcaRef, progress=None, cancelled=None) -> Nca:
        src = Source(ref.path, ref.offset, ref.size)
        self._srcs.append(src)
        if ref.ncz:
            k = (ref.path, ref.offset)
            if k not in self._tmp:
                os.makedirs(self.work, exist_ok=True)
                out = os.path.join(self.work, ref.name[:-4] + ".nca")
                to_nca(src, out, progress, cancelled)
                self._tmp[k] = out
            src = Source(self._tmp[k])
            self._srcs.append(src)
        return Nca(src, self.keys, ref.name, self.titlekeys)

    def header(self, ref: NcaRef) -> Nca:
        """Solo la cabecera (también de un NCZ, que la guarda tal cual): para comprobar claves sin descifrar."""
        src = Source(ref.path, ref.offset, ref.size)
        self._srcs.append(src)
        return Nca(src, self.keys, ref.name, self.titlekeys)

    def close(self):
        for s in self._srcs:
            s.close()
        self._srcs.clear()
        for p in self._tmp.values():
            try:
                os.remove(p)
            except OSError:
                pass
        self._tmp.clear()


def parse_ticket(data: bytes) -> tuple[bytes, bytes]:
    """(rights id, title key cifrada) de un ticket común."""
    sig = struct.unpack_from("<I", data, 0)[0]
    body = 4 + _SIG.get(sig, 0x13C)
    if len(data) < body + 0x170:
        raise Nx1Error(tr("Ticket dañado"))
    if data[body + 0x141] != 0:
        raise Nx1Error(tr("Ticket personalizado (atado a una consola): este NSP no se puede descifrar con "
                          "prod.keys. Usa un NSP con ticket común."))
    return data[body + 0x160:body + 0x170], data[body + 0x40:body + 0x50]


def parse_cnmt(data: bytes) -> tuple[int, int, int, int, list[tuple[bytes, int, int]]]:
    """(title id, versión, tipo, id relacionado, [(id del NCA, tipo, id_offset)])."""
    tid, ver, typ = struct.unpack_from("<QIB", data, 0)
    ext_size, count = struct.unpack_from("<HH", data, 0xE)
    related = struct.unpack_from("<Q", data, 0x20)[0] if ext_size >= 8 else 0
    recs = []
    at = 0x20 + ext_size
    for i in range(count):
        r = at + i * 0x38
        if r + 0x38 > len(data):
            break
        recs.append((data[r + 0x20:r + 0x30], data[r + 0x36], data[r + 0x37]))
    return tid, ver, typ, related, recs


def _iter_files(paths: list[str]) -> list[str]:
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, _d, fs in os.walk(p):
                out += [os.path.join(root, f) for f in sorted(fs) if f.lower().endswith(EXTS)]
        elif os.path.isfile(p):
            out.append(p)
    seen, res = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            res.append(p)
    return res


def scan(paths: list[str], keys: Keys, work: str, progress=None, cancelled=None,
         lookup=None) -> tuple[list[Game], list[str]]:
    """([juegos], [avisos por archivo]). Lee solo cabeceras, CNMT, tickets y el control (nombre e icono).
    lookup(title_id) -> nombre: dónde buscarlo si el NACP no trae uno de verdad (la eShop)."""
    files = _iter_files(paths)
    contents: list[Content] = []
    warnings: list[str] = []
    op = Opener(keys, work)
    try:
        for n, path in enumerate(files):
            if cancelled and cancelled():
                from ..writer import Cancelled
                raise Cancelled()
            if progress:
                progress((n, len(files), os.path.basename(path)))
            try:
                src, entries, _kind = open_container(path)
            except Nx1Error as e:
                warnings.append(f"{os.path.basename(path)}: {e}")
                log.warn("scan: %s: %s", path, e)
                continue
            log.info("scan: %s (%s, %s bytes): %s", path, _kind, f"{src.size:,}",
                     ", ".join(f"{e.name}={e.size:,}" for e in entries))
            try:
                for e in entries:
                    if e.name.lower().endswith(".tik"):
                        try:
                            rid, key = parse_ticket(src.read(e.offset, min(e.size, 0x400)))
                            op.titlekeys[rid] = key
                        except Nx1Error as err:
                            warnings.append(f"{os.path.basename(path)}: {err}")
                by_id = {}
                for e in entries:
                    low = e.name.lower()
                    if low.endswith((".nca", ".ncz")):
                        by_id[low.split(".")[0]] = NcaRef(path, e.name, e.offset, e.size)
                metas = [r for r in by_id.values() if ".cnmt." in r.name.lower()]
                if not metas:
                    warnings.append(tr("{name}: no tiene metadatos (CNMT)", name=os.path.basename(path)))
                for m in metas:
                    try:
                        nca = op.nca(m)
                        sec = nca.first_pfs0()
                        files_ = sec.pfs0() if sec else []
                        cn = next(((o, s) for name, o, s in files_ if name.lower().endswith(".cnmt")), None)
                        if cn is None:
                            raise Nx1Error(tr("CNMT vacío"))
                        tid, ver, typ, related, recs = parse_cnmt(sec.read(cn[0], cn[1]))
                    except Nx1Error as err:
                        warnings.append(f"{os.path.basename(path)}: {err}")
                        log.warn("scan: %s: CNMT %s: %s", path, m.name, err)
                        continue
                    log.info("scan:   CNMT %s: tid=%016X v%d tipo=%s relacionado=%016X contenidos=%s", m.name, tid, ver,
                             KIND.get(typ, hex(typ)), related,
                             ", ".join(f"{cid.hex()}:{ct}/{io}{'' if cid.hex() in by_id else ' (FALTA)'}"
                                       for cid, ct, io in recs))
                    if typ not in KIND:
                        continue
                    app_id = tid if typ == APP else (related or (tid & ~0xFFF if typ == PATCH else
                                                                   (tid - 0x1000) & ~0xFFF))
                    c = Content(typ, tid, ver, app_id, path=path)
                    for cid, ctype, idoff in recs:
                        ref = by_id.get(cid.hex())
                        if ref is not None and idoff == 0 and ctype in (C_PROGRAM, C_DATA, C_CONTROL):
                            c.ncas.setdefault(ctype, ref)
                    contents.append(c)
            finally:
                src.close()
        games = _group(contents)
        for g in games:
            _read_control(g, op, warnings, lookup)
            _check_keys(g, op)
            log.info("scan: juego %s «%s» (%s): base=%s update=%s dlc=%s ok=%s problemas=%s omitidos=%s",
                     g.tid, g.title, g.title_from or "nacp",
                     os.path.basename(g.base.path) if g.base else "-",
                     f"v{g.patch.version} {os.path.basename(g.patch.path)}" if g.patch else "-",
                     [f"{a.title_id:016X}" for a in g.addons], g.ok, g.problems, g.skipped)
        for w in warnings:
            log.warn("scan: aviso: %s", w)
        return games, warnings
    finally:
        op.close()


def _group(contents: list[Content]) -> list[Game]:
    games: dict[int, Game] = {}
    for c in sorted(contents, key=lambda c: (c.app_id, c.kind, -c.version)):
        g = games.setdefault(c.app_id, Game(c.app_id))
        name = os.path.basename(c.path)
        if c.kind == APP:
            if g.base is None:
                g.base = c
            else:
                g.skipped.append(tr("{name}: juego base repetido", name=name))
        elif c.kind == PATCH:
            if g.patch is None:
                g.patch = c
            else:
                g.skipped.append(tr("{name}: actualización más vieja (se usa la v{v})", name=name, v=g.patch.version))
        elif c.kind == ADDON:
            if any(a.title_id == c.title_id for a in g.addons):
                g.skipped.append(tr("{name}: DLC repetido", name=name))
            else:
                g.addons.append(c)
    for g in games.values():
        if g.base is None:
            g.problems.append(tr("Falta el juego base: sin él no se puede hacer el NUP"))
        elif C_PROGRAM not in g.base.ncas:
            g.problems.append(tr("El juego base no trae su programa"))
        if g.patch and C_PROGRAM not in g.patch.ncas:
            g.problems.append(tr("La actualización no trae su programa"))
        for a in g.addons:
            if C_DATA not in a.ncas:
                g.problems.append(tr("El DLC {tid} no trae sus datos", tid=f"{a.title_id:016X}"))
        g.addons.sort(key=lambda a: a.title_id)
    return sorted(games.values(), key=lambda g: g.app_id)


def _check_keys(g: Game, op: Opener) -> None:
    """¿Se pueden descifrar el programa y los datos? (claves de la generación que pide y title keys)."""
    for c, t in [(g.base, C_PROGRAM), (g.patch, C_PROGRAM), *[(a, C_DATA) for a in g.addons]]:
        ref = c.ncas.get(t) if c else None
        if ref is None:
            continue
        try:
            op.header(ref).key()
        except Nx1Error as e:
            if str(e) not in g.problems:
                g.problems.append(str(e))


def best_name(titles: dict[str, str]) -> str:
    """El nombre de verdad del NACP: en-us si vale, si no el primero que valga. Algunos juegos traen en la
    versión 0 un nombre de relleno («x»); con menos de 3 letras no se da por bueno."""
    order = ["en-us", "en-gb", "es", "es-419", "fr", "de", "it", "pt", "pt-br", "nl", "ja"]
    for k in order + [k for k in titles if k not in order]:
        v = (titles.get(k) or "").strip()
        if len(v) >= 3:
            return v
    return ""


def name_from_file(path: str) -> str:
    """«Juego [0100…][v0] (EU).nsp» -> «Juego»."""
    stem = os.path.splitext(re.split(r"[\\/]", path)[-1])[0]
    stem = re.sub(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}", " ", stem).replace("_", " ")
    stem = re.sub(r"\s+", " ", stem).strip(" -.")
    return stem if len(stem) >= 3 and not re.fullmatch(r"[0-9A-Fa-f]{16}", stem) else ""


def fix_nacp(nacp: bytes, title: str) -> bytes:
    """Pone `title` en los idiomas del NACP que no tienen un nombre de verdad (vacíos o de relleno)."""
    d = bytearray(nacp)
    raw = title.encode("utf-8")[:0x1FF]
    for i in range(16):
        at = i * 0x300
        cur = d[at:at + 0x200].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
        if len(cur) < 3:
            d[at:at + 0x200] = raw.ljust(0x200, b"\0")
    return bytes(d)


def set_publisher(nacp: bytes, publisher: str) -> bytes:
    """Pone `publisher` como editor en todos los idiomas del NACP que tienen nombre."""
    d = bytearray(nacp)
    raw = publisher.encode("utf-8")[:0xFF]
    for i in range(16):
        at = i * 0x300
        if len(d) >= at + 0x300 and d[at:at + 0x200].strip(b"\0"):
            d[at + 0x200:at + 0x300] = raw.ljust(0x100, b"\0")
    return bytes(d)


def _read_control(g: Game, op: Opener, warnings: list[str], lookup=None) -> None:
    for c in (g.patch, g.base):
        ref = c.ncas.get(C_CONTROL) if c else None
        if ref is None:
            continue
        try:
            nca = op.nca(ref)
            if nca.content_type != CONTROL or nca.romfs() is None:
                continue
            read = nca.romfs().romfs_reader()
            files = {f.path: f for f in romfs_files(read)}
            nacp = files.get("control.nacp")
            if nacp:
                g.nacp = read(nacp.offset, nacp.size)
                info = parse_nacp(g.nacp)
                g.title = best_name(info["titles"])
                g.publisher = info["publisher"] or ""
                g.display_version = info["display_version"] or ""
            icon = files.get("icon_AmericanEnglish.dat") or next(
                (f for p, f in sorted(files.items()) if p.startswith("icon_") and p.endswith(".dat")), None)
            if icon:
                g.icon = read(icon.offset, icon.size)
            break
        except Nx1Error as e:
            warnings.append(f"{g.tid}: {e}")
            if not g.problems:
                g.problems.append(str(e))
            break
    if not g.title and lookup:                      # sin nombre de verdad en el NACP: la eShop, por su Title ID
        try:
            g.title = (lookup(g.tid) or "").strip()
            g.title_from = "eshop" if g.title else ""
        except Exception:  # noqa: BLE001
            g.title = ""
    if not g.title:                                 # o el nombre del archivo
        g.title = name_from_file(g.base.path if g.base else (g.files[0] if g.files else "")) or g.tid
        g.title_from = "file" if g.title != g.tid else "tid"
    if g.title_from:
        g.title_guessed = True
        if g.nacp and g.title != g.tid:
            g.nacp = fix_nacp(g.nacp, g.title)


# ------------------------------------------------------------------------------------------- escritura
def _extract_tree(read, items, dest: str, tick, cancelled) -> None:
    for f in items:
        if cancelled and cancelled():
            from ..writer import Cancelled
            raise Cancelled()
        out = os.path.join(dest, *f.path.split("/"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as fo:
            done = 0
            while done < f.size:
                n = min(4 << 20, f.size - done)
                fo.write(read(f.offset + done, n))
                done += n
                tick(n, f.path)


def _exefs(nca: Nca, dest: str, tick, cancelled) -> None:
    sec = nca.exefs()
    if sec is None:
        raise Nx1Error(tr("«{name}» no tiene ExeFS", name=nca.name))
    os.makedirs(dest, exist_ok=True)
    from .fs import RomFile
    _extract_tree(sec.read, [RomFile(n, o, s) for n, o, s in sec.pfs0()], dest, tick, cancelled)


def to_raw(g: Game, keys: Keys, out_dir: str, work: str, progress=None, cancelled=None) -> str:
    """Escribe out_dir (que se crea de cero) con la carpeta RAW del juego. Devuelve out_dir."""
    if not g.ok:
        raise Nx1Error("; ".join(g.problems) or tr("Falta el juego base: sin él no se puede hacer el NUP"))
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir)
    op = Opener(keys, work)
    try:
        # title keys de todos los archivos del juego
        for path in g.files:
            src, entries, _k = open_container(path)
            try:
                for e in entries:
                    if e.name.lower().endswith(".tik"):
                        rid, key = parse_ticket(src.read(e.offset, min(e.size, 0x400)))
                        op.titlekeys[rid] = key
            finally:
                src.close()
        state = {"done": 0, "total": 0, "phase": ""}

        def tick(n, name):
            state["done"] += n
            if progress:
                progress((state["done"], max(state["total"], state["done"]), name, state["phase"]))

        def phase(text):
            state["phase"] = text

        # lo que hay que escribir, para la barra de progreso
        base = op.nca(g.base.ncas[C_PROGRAM], None, cancelled)
        base_rom = base.romfs()
        jobs = []
        base_read = base_rom.romfs_reader() if base_rom else None
        base_files = romfs_files(base_read) if base_read else []
        jobs.append(("base", base, base_read, base_files))
        if g.patch:
            pn = op.nca(g.patch.ncas[C_PROGRAM], None, cancelled)
            pr = pn.romfs()
            p_read = pr.romfs_reader(base_rom) if pr else None
            jobs.append((os.path.join("updates", str(g.patch.version)), pn, p_read, romfs_files(p_read) if p_read else []))
        for a in g.addons:
            an = op.nca(a.ncas[C_DATA], None, cancelled)
            ar = an.romfs()
            a_read = ar.romfs_reader() if ar else None
            jobs.append((os.path.join("dlc", f"{a.title_id:016x}"), None, a_read, romfs_files(a_read) if a_read else []))
        state["total"] = sum(sum(f.size for f in files) for *_x, files in jobs)

        log.info("to_raw %s: %s -> %s (%s bytes de RomFS)", g.tid,
                 [(sub, len(files)) for sub, _n, _r, files in jobs], out_dir, f"{state['total']:,}")
        for sub, nca, read, files in jobs:
            dest = os.path.join(out_dir, sub)
            log.info("to_raw %s: %s (%d archivos)", g.tid, sub, len(files))
            phase(tr("Descifrando {what}", what=sub.replace(os.sep, "/")))
            if nca is not None:
                _exefs(nca, os.path.join(dest, "exefs"), tick, cancelled)
            if files:
                _extract_tree(read, files, os.path.join(dest, "romfs"), tick, cancelled)
        if g.nacp:
            with open(os.path.join(out_dir, "control.nacp"), "wb") as fh:
                fh.write(g.nacp)
        if g.icon:
            with open(os.path.join(out_dir, "icon.jpg"), "wb") as fh:
                fh.write(g.icon)
        if g.addons:                         # el nombre del NCA de datos de cada DLC (para la marca .ok de N Launcher)
            with open(os.path.join(out_dir, DLC_NCA_FILE), "w", encoding="utf-8", newline="\n") as fh:
                for a in g.addons:
                    fh.write(f"{a.title_id:016x}={a.ncas[C_DATA].name}\n")
        return out_dir
    except BaseException as e:
        log.error("to_raw %s: %s", g.tid, e, exc=e)
        op.close()
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    finally:
        op.close()
