"""Pasar a la SD: qué hay en SALIDA para la consola, y dónde está la tarjeta SD (en un lector del PC o por MTP).

SALIDA lo tiene todo «a pelo» (los NUP y las carpetas extraídas). Aquí se elige para qué lanzador es (FOR_NL /
FOR_NX2) y al pasar se deja como lo quiere ese lanzador (sdcopy.game_copies):

    NUP       una columna por conversión: RAW · ZSTD MIN · ZSTD MED · ZSTD MAX · LZ4B
              N Launcher: a su carpeta de juegos (la de su menú).
              NX2-Flow:   RAW o LZ4B, preparado (/nx2-flow/games/<Juego>/ con el NUP, su código y romfs.map);
                          ZSTD, tal cual a /nx2-flow/games/. Con sus carátulas.
    CARPETA   las extraídas:
              N Launcher   [TID][FILES][N-LAUNCHER]/switch/n-launcher/<id>/game  ->  raíz de la SD
              NX2-Flow     [TID][FILES][NX2-FLOW]/nx2-flow/games/<Juego>          ->  raíz de la SD (con sus carátulas
                                                                                       si es para NX2-Flow)
              RAW          [TID][FILES][RAW]/<Juego>/ (base/ updates/ dlc/)        ->  la carpeta de juegos del
                                                                                       lanzador elegido

Un formato solo se puede elegir si su estructura existe en SALIDA. Uno por juego.
"""
from __future__ import annotations

import json
import os
import re
import string
import subprocess
import sys
from dataclasses import dataclass, field

from .archive import FILES_TAG, FINAL_DIR, NLAUNCHER_TAG, RAW_FILES_TAG, SD_GAMES, SD_NLAUNCHER
from ..i18n import N_
from .infofile import ICON_NAME, INFO_NAME, read_header

NUP_TO_NX2, NUP_TO_NL = "nup_nx2", "nup_nl"         # adónde van los NUP (y los dos tipos de NUP del NRO)
DIR_NX2, DIR_NL, DIR_RAW = "dir_nx2", "dir_nl", "dir_raw"
# los NUP, uno por conversión: (clave, nombre, la etiqueta de su carpeta de SALIDA)
NUP_FORMATS = [
    ("nup_raw", "RAW", "NUP][RAW"),
    ("nup_zmin", "ZSTD MIN", "NUP][ZSTD][MIN"),
    ("nup_zmed", "ZSTD MED", "NUP][ZSTD][MED"),
    ("nup_zmax", "ZSTD MAX", "NUP][ZSTD][MAX"),
    ("nup_lz4b", "LZ4B", "NUP][LZ4B"),
]
FOR_NL, FOR_NX2 = "nlauncher", "nx2flow"          # para qué lanzador se pasa
PREPARED_NUPS = ("nup_raw", "nup_lz4b")            # (para NX2-Flow, estos van preparados)
NUP_KEYS = [k for k, _n, _t in NUP_FORMATS]
_NUP_BY_TAG = {t: k for k, _n, t in NUP_FORMATS}
# (clave, grupo, nombre, color): las columnas, en orden. Los colores, los del NRO
FORMATS = [(k, "NUP", n, "#f5b400") for k, n, _t in NUP_FORMATS] + [
    (DIR_NL, N_("Carpeta"), "N Launcher", "#a070f0"),
    (DIR_NX2, N_("Carpeta"), "NX2-Flow", "#20b0e0"),
    (DIR_RAW, N_("Carpeta"), "RAW", "#c8c8c8"),
]
EXCLUSIVE = [set(NUP_KEYS) | {DIR_NL, DIR_NX2, DIR_RAW}]   # (un formato por juego)
DEFAULT_FORMAT = DIR_NL
NL_GAMES_DEFAULT = "switch/n-launcher/input"     # la carpeta de juegos de N Launcher si su menú no dice otra


def tree_size(path: str) -> int:
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for root, _d, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _info_title(path: str) -> str:
    """«title=…» de un info.txt de N Launcher o de NX2-Flow."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("title="):
                    return line[6:].strip()
    except OSError:
        pass
    return ""


@dataclass
class Entry:
    """Un formato de un juego: lo que se copia (src) y adónde, relativo a la raíz de la SD (dest).
    root=True: src es una carpeta cuyo contenido se copia tal cual en la raíz de la SD."""
    key: str
    src: str
    dest: str
    size: int
    root: bool = True
    label: str = ""                 # el NUP: su variante (RAW, ZSTD MED, LZ4B…)
    to: str = ""                    # el NUP: a qué carpeta de juegos va (NUP_TO_NX2 / NUP_TO_NL)


@dataclass
class SalidaGame:
    tid: str
    title: str
    folder: str                     # SALIDA\[TID]
    icon: str | None = None
    formats: dict[str, list[Entry]] = field(default_factory=dict)   # (el NUP puede tener varias variantes)
    header: dict = field(default_factory=dict)                       # su info.txt (CONSOLA, EDITOR…)

    def has(self, key: str) -> bool:
        return bool(self.formats.get(key))

    def entry(self, key: str, nup_to: str = NUP_TO_NL) -> "Entry | None":
        """Lo que se copia para esa columna (un NUP: a la carpeta de juegos elegida)."""
        es = self.formats.get(key) or []
        if key in NUP_KEYS:
            return next((e for e in es if e.to == nup_to), es[0] if es else None)
        return es[0] if es else None


def _nups_in(games_dir: str) -> list[str]:
    """Los NUP de una carpeta «nx2-flow/games»: Juego.nup, Juego.nup/ (partes 00, 01…) o Juego.nup.001…"""
    out = []
    try:
        names = sorted(os.listdir(games_dir))
    except OSError:
        return out
    for n in names:
        low = n.lower()
        if low.endswith(".nup") or re.fullmatch(r".+\.nup\.0*1", low):
            out.append(os.path.join(games_dir, n))
    return out


def _nup_parts(path: str) -> list[str]:
    """Todas las partes de un NUP «Juego.nup.001» (las demás, .002…); uno entero o en carpeta, solo él."""
    m = re.fullmatch(r"(.+\.nup)\.(0*1)", path, re.I)
    if not m:
        return [path]
    base, width = m.group(1), len(m.group(2))
    parts, i = [], 1
    while os.path.exists(f"{base}.{i:0{width}d}"):
        parts.append(f"{base}.{i:0{width}d}")
        i += 1
    return parts


def scan_game(folder: str) -> SalidaGame | None:
    m = re.fullmatch(r"\[([0-9A-Fa-f]{16})\]", os.path.basename(folder))
    if not m or not os.path.isdir(folder):
        return None
    tid = m.group(1).upper()
    head = read_header(os.path.join(folder, INFO_NAME))
    g = SalidaGame(tid, head.get("NOMBRE", ""), folder, header=head)
    icon = os.path.join(folder, ICON_NAME)
    g.icon = icon if os.path.isfile(icon) else None
    for name in sorted(os.listdir(folder)):
        sub = os.path.join(folder, name)
        if not os.path.isdir(sub) or not name.upper().startswith(f"[{tid}]"):
            continue
        tag = name[len(tid) + 3:-1] if name.endswith("]") else ""
        if tag == NLAUNCHER_TAG:
            home = os.path.join(sub, *SD_NLAUNCHER.split("/"), tid.lower(), "game")
            if os.path.isfile(os.path.join(home, "info.txt")):
                g.formats.setdefault(DIR_NL, []).append(Entry(DIR_NL, sub, "", tree_size(sub)))
                g.title = g.title or _info_title(os.path.join(home, "info.txt"))
                if not g.icon and os.path.isfile(os.path.join(home, "icon.jpg")):
                    g.icon = os.path.join(home, "icon.jpg")
        elif tag == FILES_TAG:
            games = os.path.join(sub, *SD_GAMES.split("/"))
            dirs = [d for d in (sorted(os.listdir(games)) if os.path.isdir(games) else [])
                    if os.path.isdir(os.path.join(games, d))]
            if dirs:
                g.formats.setdefault(DIR_NX2, []).append(Entry(DIR_NX2, sub, "", tree_size(sub)))
                g.title = g.title or _info_title(os.path.join(games, dirs[0], "info.txt")) or dirs[0]
        elif tag == RAW_FILES_TAG:                      # la carpeta RAW: <Juego>/ con base/, updates/, dlc/
            dirs = [d for d in sorted(os.listdir(sub)) if os.path.isdir(os.path.join(sub, d, "base"))]
            if dirs:
                g.formats[DIR_RAW] = [Entry(DIR_RAW, os.path.join(sub, dirs[0]), "", tree_size(sub), root=False)]
                g.title = g.title or dirs[0]
        elif tag in _NUP_BY_TAG:
            key = _NUP_BY_TAG[tag]
            label = tag[5:].replace("][", " ")
            for nup in _nups_in(os.path.join(sub, *SD_GAMES.split("/"))):
                size = sum(tree_size(p) for p in _nup_parts(nup))
                g.formats[key] = [Entry(key, sub, "", tree_size(sub), label=label, to=NUP_TO_NX2),
                                  Entry(key, nup, NL_GAMES_DEFAULT, size, root=False, label=label, to=NUP_TO_NL)]
                if not g.title:
                    stem = re.sub(r"\.nup(\.\d+)?$", "", os.path.basename(nup), flags=re.I)
                    g.title = re.split(r"\s*\[", stem, maxsplit=1)[0]
                break                                   # un NUP por variante
    if not g.formats:
        return None
    g.title = g.title or tid
    return g


def scan_salida(site: str) -> list[SalidaGame]:
    root = os.path.join(site, FINAL_DIR)
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    out = [g for g in (scan_game(os.path.join(root, n)) for n in names) if g]
    out.sort(key=lambda g: g.title.lower())
    return out


def default_marks(g: SalidaGame, launcher: str = FOR_NL) -> set[str]:
    """Por defecto, lo recomendado si está: para N Launcher, su carpeta; para NX2-Flow, el NUP LZ4B (si no, su
    carpeta)."""
    for k in ((DIR_NL,) if launcher == FOR_NL else ("nup_lz4b", DIR_NX2)):
        if g.has(k):
            return {k}
    return set()


# ============================================================================ dónde está la SD
@dataclass
class Target:
    """Una tarjeta SD a la que se puede pasar: en un lector («card») o la consola por MTP («mtp»)."""
    kind: str                       # "card" | "mtp"
    name: str                       # lo que se enseña
    path: str                       # card: «E:\»; mtp: la ruta del almacenamiento en el Shell de Windows
    fs: str = ""                    # card: exFAT / FAT32
    free: int | None = None
    total: int | None = None
    ours: bool = False              # mtp: es el NRO NUP Uplink (si no, otro programa MTP)
    device: str = ""                # mtp: la ruta del dispositivo en «Este equipo»
    storage: str = ""               # mtp: el nombre de su almacenamiento («SD Card»)

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.path}"


SD_FILESYSTEMS = ("EXFAT", "FAT32")


SWITCH_MARKS = ("Nintendo", "switch", "atmosphere", "nx2-flow", "kaihen")   # lo que tiene la SD de una Switch


def looks_like_switch_sd(root: str) -> bool:
    try:
        names = {n.lower() for n in os.listdir(root)}
    except OSError:
        return False
    return any(m.lower() in names for m in SWITCH_MARKS)


def _win_cards() -> list[Target]:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    k32.SetErrorMode(1)                          # sin «inserte un disco» en lectores vacíos
    mask = k32.GetLogicalDrives()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        root = f"{letter}:\\"
        dtype = k32.GetDriveTypeW(root)
        if dtype != 2:                           # solo medios extraíbles
            continue
        label = ctypes.create_unicode_buffer(261)
        fsname = ctypes.create_unicode_buffer(261)
        serial, maxlen, flags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        if not k32.GetVolumeInformationW(root, label, 261, ctypes.byref(serial), ctypes.byref(maxlen),
                                         ctypes.byref(flags), fsname, 261):
            continue                             # lector sin tarjeta
        fs = fsname.value.upper()
        if fs not in SD_FILESYSTEMS:
            continue                             # una tarjeta SD de Switch: exFAT o FAT32
        free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
        k32.GetDiskFreeSpaceExW(root, ctypes.byref(free), ctypes.byref(total), None)
        name = f"{root} {label.value}".strip()
        out.append(Target("card", name, root, "exFAT" if fs == "EXFAT" else fs, free.value, total.value))
    return out


def _posix_cards(roots=("/media", "/run/media", "/Volumes", "/mnt")) -> list[Target]:
    out = []
    for base in roots:
        try:
            subs = [os.path.join(base, n) for n in sorted(os.listdir(base))]
        except OSError:
            continue
        cands = []
        for s in subs:                           # /media/<usuario>/<tarjeta> o /Volumes/<tarjeta>
            cands.append(s)
            try:
                cands += [os.path.join(s, n) for n in sorted(os.listdir(s)) if os.path.isdir(os.path.join(s, n))]
            except OSError:
                pass
        for c in cands:
            if os.path.isdir(c) and looks_like_switch_sd(c):
                try:
                    st = os.statvfs(c)
                    free, total = st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize
                except OSError:
                    free = total = None
                out.append(Target("card", c, c, "", free, total))
    return out


def find_cards() -> list[Target]:
    """Tarjetas SD en los lectores del PC: medios extraíbles en exFAT o FAT32."""
    try:
        return _win_cards() if sys.platform == "win32" else _posix_cards()
    except Exception:
        return []


# MTP: los dispositivos portátiles de «Este equipo» (Shell de Windows) con su almacenamiento «SD Card».
# El NRO NUP Uplink se presenta como 057e:201d con número de serie «NUP-UPLINK» (antes, «NUP-MTP» / «LSM-NUP-MTP»).
OUR_SERIALS = ("nup-uplink", "nup-mtp")
_PS_MTP = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sh = New-Object -ComObject Shell.Application
$out = @()
foreach ($d in $sh.NameSpace(17).Items()) {
  if ($d.Path -notmatch 'usb#vid_') { continue }
  $st = @()
  try {
    foreach ($s in $d.GetFolder.Items()) {
      $st += [pscustomobject]@{ name = $s.Name; path = $s.Path;
        free = $s.ExtendedProperty('System.FreeSpace'); total = $s.ExtendedProperty('System.Capacity') }
    }
  } catch {}
  $out += [pscustomobject]@{ name = $d.Name; path = $d.Path; storages = $st }
}
ConvertTo-Json -InputObject @($out) -Depth 4 -Compress
"""


def parse_mtp(text: str) -> list[Target]:
    """Lo que devuelve el script de PowerShell -> almacenamientos «SD Card» (el nuestro primero)."""
    try:
        devs = json.loads(text.strip() or "[]")
    except ValueError:
        return []
    if isinstance(devs, dict):
        devs = [devs]
    out = []
    for d in devs or []:
        dpath = str(d.get("path") or "")
        ours = any(k in dpath.lower() for k in OUR_SERIALS)
        sts = d.get("storages") or []
        if isinstance(sts, dict):
            sts = [sts]
        for s in sts:
            sname = str(s.get("name") or "")
            if sname.lower() != "sd card":       # «Saves» y otros: no
                continue

            def num(v):
                try:
                    return int(v)
                except (TypeError, ValueError):
                    return None
            name = f"{d.get('name') or 'MTP'} · {sname}" + (" · NUP Uplink" if ours else "")
            out.append(Target("mtp", name, str(s.get("path") or ""), "", num(s.get("free")), num(s.get("total")),
                              ours, dpath, sname))
    out.sort(key=lambda t: not t.ours)
    return out


def find_mtp() -> list[Target]:
    """La consola por MTP (solo Windows)."""
    if sys.platform != "win32":
        return []
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", _PS_MTP], capture_output=True, timeout=25,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return parse_mtp(r.stdout.decode("utf-8", "replace"))
    except Exception:
        return []


def find_targets() -> list[Target]:
    return find_cards() + find_mtp()


def nl_games_from_cfg(text: str) -> str:
    """La carpeta de juegos de N Launcher que dice su menu.cfg (games=/…), si no, la de siempre."""
    for line in text.splitlines():
        if line.startswith("games="):
            v = line[6:].strip().replace("\\", "/").strip("/")
            if v.lower().startswith("sdmc:"):
                v = v[5:].strip("/")
            if v and ".." not in v.split("/"):
                return v
    return NL_GAMES_DEFAULT


def nl_games_dir(card_root: str) -> str:
    """La carpeta de juegos de N Launcher en una tarjeta del lector."""
    try:
        with open(os.path.join(card_root, *SD_NLAUNCHER.split("/"), "menu.cfg"), encoding="utf-8",
                  errors="replace") as fh:
            return nl_games_from_cfg(fh.read())
    except OSError:
        return NL_GAMES_DEFAULT
