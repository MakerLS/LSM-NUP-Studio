"""Pasar a la SD: copiar los formatos marcados de SALIDA a la tarjeta SD, en un lector del PC o en la consola
por MTP (NUP Uplink), con el Shell de Windows.

Reglas:
  · Los nombres que van a la SD se pasan a ASCII: la SD de Switch 2 no lista nombres con otros caracteres.
  · Un archivo que ya está en la SD con el mismo tamaño se da por copiado y se salta (así se puede seguir una
    copia cortada); uno con otro tamaño se reemplaza, después de avisar.
  · Los info.txt y .ok van al final de cada formato: N Launcher da por lista una carpeta con info.txt.
  · Un juego que está puesto en un donante (sdmc:/nx2-flow/.layered) no se toca: hay que liberarlo antes.
  · En FAT32 ningún archivo puede pasar de 4 GiB; y lo que se copia tiene que caber.
  · Lo de cada lanzador se hace aquí (game_copies), no en SALIDA: las carátulas de NX2-Flow y el NUP preparado para
    NX2-Flow (su código y romfs.map, junto al NUP en la SD).
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from dataclasses import dataclass, field

from ..i18n import N_, tr
from . import tosd
from .writer import Cancelled

FAT32_MAX = 4 * 1024 ** 3 - 1
LAST_NAMES = ("info.txt", ".ok")            # van los últimos de cada formato
CHUNK = 8 * 1024 * 1024
PART_SUFFIX = ".lsmpart"
PHASE = N_("Pasando a la SD")
STATE = "nx2-flow/.layered"                 # el juego que está puesto en un donante (N Launcher / NX2-Flow)


def sd_name(name: str) -> str:
    """Un nombre que la SD de Switch 2 sabe listar: ASCII, sin los caracteres que FAT/exFAT no admiten."""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = "".join(ch if 32 <= ord(ch) < 127 and ch not in '<>:"/\\|?*' else "_" for ch in s)
    s = s.rstrip(" .")
    return s or "_"


def sd_rel(*parts: str) -> str:
    out = []
    for p in parts:
        out += [sd_name(x) for x in p.replace("\\", "/").split("/") if x and x != "."]
    return "/".join(out)


@dataclass
class Copy:
    src: str                        # archivo del PC
    rel: str                        # su sitio en la SD, «a/b/c» (ya en ASCII)
    size: int
    tid: str = ""


def entry_copies(e: tosd.Entry, nl_dir: str, tid: str = "") -> list[Copy]:
    """Los archivos de un formato y su sitio en la SD, los info.txt / .ok al final."""
    out: list[Copy] = []
    if e.root:                                          # el contenido de la carpeta, a la raíz de la SD
        for root, dirs, files in os.walk(e.src):
            dirs.sort()
            rel_dir = os.path.relpath(root, e.src)
            for f in sorted(files):
                p = os.path.join(root, f)
                out.append(Copy(p, sd_rel(rel_dir, f), os.path.getsize(p), tid))
    else:                                               # un NUP a la carpeta de juegos de N Launcher
        if os.path.isdir(e.src):                        # Juego.nup/ con sus partes 00, 01…
            base = os.path.basename(e.src)
            for root, dirs, files in os.walk(e.src):
                dirs.sort()
                rel_dir = os.path.relpath(root, e.src)
                for f in sorted(files):
                    p = os.path.join(root, f)
                    out.append(Copy(p, sd_rel(nl_dir, base, rel_dir, f), os.path.getsize(p), tid))
        else:
            for p in tosd._nup_parts(e.src):
                out.append(Copy(p, sd_rel(nl_dir, os.path.basename(p)), os.path.getsize(p), tid))
    out.sort(key=lambda c: c.rel.rsplit("/", 1)[-1] in LAST_NAMES)     # (estable: el resto, en su orden)
    return out


# ============================================================================ lo de cada lanzador
def _put(gen: str, rel: str, data: bytes) -> str:
    """Un archivo generado para la SD, guardado en gen/ (la zona temporal del juego)."""
    p = os.path.join(gen, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(data)
    return p


def _console_icon(g: tosd.SalidaGame) -> bytes | None:
    """El icono de las carátulas: el de SALIDA y, si el juego es de Switch 1, con el marco (el mismo que llevan ya
    los NUP y las carpetas de SALIDA)."""
    if not g.icon:
        return None
    try:
        with open(g.icon, "rb") as fh:
            icon = fh.read()
    except OSError:
        return None
    if (g.header.get("CONSOLA") or "").strip() == "Switch 1":
        from .icons import frame_switch1
        return frame_switch1(icon) or icon
    return icon


def _prepared(g: tosd.SalidaGame, e: tosd.Entry, icon: bytes | None, gen: str, notes: list) -> list[Copy] | None:
    """NX2-Flow, NUP RAW o LZ4B: /nx2-flow/games/<Juego>/ con el NUP (game.nup), su código y romfs.map (como lo
    prepara NX2-Flow 0.9.0+ para LayeredFS, sin desempaquetar). None si no se puede (y entonces va tal cual)."""
    from .nx2flow import folder_name_for
    from .nx2prep import PrepError, build_prepared, card_layout
    from .reader import NupReader
    name = folder_name_for(g.title or "", g.tid)
    home = f"{tosd.SD_GAMES}/{name}"
    layout = card_layout(e.src, "/" + home)
    try:
        with NupReader(e.src) as r:
            _pkg, m = r.app_meta()
        out = os.path.join(gen, "prep")
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        build_prepared(out, [(e.src, [("/" + home + "/" + rel, size) for _p, rel, size in layout])], "/" + home,
                       int(g.tid, 16), m.title or g.title, m.publisher or "", m.display_version or "",
                       m.icon, m.nacp)
    except (PrepError, ValueError, OSError) as ex:
        notes.append(tr("{game}: el NUP va tal cual (no se ha podido preparar: {why})", game=g.title, why=ex))
        return None
    cs = [Copy(p, sd_rel(home, rel), size, g.tid) for p, rel, size in layout]
    for root, dirs, files in os.walk(out):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(root, f)
            cs.append(Copy(p, sd_rel(home, os.path.relpath(p, out)), os.path.getsize(p), g.tid))
    return cs


def game_copies(g: tosd.SalidaGame, entries: list, launcher: str, nl_dir: str, gen_root: str,
                covers: bool = True, notes: list | None = None) -> list[Copy]:
    """Lo que va a la SD para un juego y un lanzador: lo de SALIDA y lo que se hace aquí (el NUP preparado y las
    carátulas de NX2-Flow). Los info.txt / .ok, al final de cada formato."""
    notes = notes if notes is not None else []
    gen = os.path.join(gen_root, g.tid)
    shutil.rmtree(gen, ignore_errors=True)
    os.makedirs(gen, exist_ok=True)
    icon = _console_icon(g) if launcher == tosd.FOR_NX2 else None
    out: list[Copy] = []
    for e in entries:
        if e.key == tosd.DIR_RAW:                       # la carpeta RAW: a la carpeta de juegos del lanzador
            games = nl_dir if launcher == tosd.FOR_NL else tosd.SD_GAMES
            base = os.path.basename(e.src)
            cs = []
            for root, dirs, files in os.walk(e.src):
                dirs.sort()
                for f in sorted(files):
                    p = os.path.join(root, f)
                    cs.append(Copy(p, sd_rel(games, base, os.path.relpath(root, e.src), f), os.path.getsize(p), g.tid))
        elif e.key in (tosd.DIR_NL, tosd.DIR_NX2) or (e.key in tosd.NUP_KEYS and launcher == tosd.FOR_NL):
            cs = entry_copies(e, nl_dir, g.tid)          # (tal cual: carpeta, o el NUP a la carpeta de N Launcher)
        elif e.key in tosd.NUP_KEYS:
            e = g.entry(e.key, tosd.NUP_TO_NL) or e      # (el archivo del NUP, no su carpeta de SALIDA)
            cs = (_prepared(g, e, icon, gen, notes) if e.key in tosd.PREPARED_NUPS else None)
            if cs is None:                               # ZSTD (o no se pudo preparar): a /nx2-flow/games/, tal cual
                from .tosd import _nup_parts
                if os.path.isdir(e.src):
                    base = os.path.basename(e.src)
                    cs = [Copy(os.path.join(e.src, f), sd_rel(tosd.SD_GAMES, base, f),
                               os.path.getsize(os.path.join(e.src, f)), g.tid) for f in sorted(os.listdir(e.src))]
                else:
                    cs = [Copy(p, sd_rel(tosd.SD_GAMES, os.path.basename(p)), os.path.getsize(p), g.tid)
                          for p in _nup_parts(e.src)]
        else:
            cs = entry_copies(e, nl_dir, g.tid)
        cs = [c for c in cs if not c.rel.startswith("nx2-flow/covers/")]   # (las de antes en SALIDA: se hacen aquí)
        cs.sort(key=lambda c: c.rel.rsplit("/", 1)[-1] in LAST_NAMES)
        out += cs
    if launcher == tosd.FOR_NX2 and covers and (icon or g.title):          # las carátulas de NX2-Flow
        try:
            from .covers import compose
            front, full = compose(icon, g.title or g.tid, (g.header.get("EDITOR") or "").strip())
            for data, rel in ((front, f"nx2-flow/covers/{g.tid.upper()}.jpg"),
                              (full, f"nx2-flow/covers/full/{g.tid.upper()}.jpg")):
                if data:
                    out.append(Copy(_put(gen, rel, data), rel, len(data), g.tid))
        except Exception as ex:  # noqa: BLE001
            notes.append(tr("{game}: sin carátulas ({why})", game=g.title, why=ex))
    return out


# ============================================================================ la SD: lector o MTP
class CardSd:
    """La tarjeta en un lector del PC."""

    def __init__(self, root: str):
        self.root = root

    def _path(self, rel: str) -> str:
        return os.path.join(self.root, *rel.split("/"))

    def sizes(self, rels: list[str], cancelled=lambda: False) -> dict[str, int]:
        out = {}
        for r in rels:
            if cancelled():
                raise Cancelled()
            p = self._path(r)
            if os.path.isfile(p):
                out[r] = os.path.getsize(p)
        return out

    def read(self, rel: str, limit: int = 1 << 20) -> bytes | None:
        try:
            with open(self._path(rel), "rb") as fh:
                return fh.read(limit)
        except OSError:
            return None

    def copy(self, copies: list[Copy], progress, cancelled) -> None:
        total = sum(c.size for c in copies)
        done = 0
        for c in copies:
            dst = self._path(c.rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            part = dst + PART_SUFFIX
            try:
                with open(c.src, "rb") as fi, open(part, "wb") as fo:
                    while True:
                        if cancelled():
                            raise Cancelled()
                        b = fi.read(CHUNK)
                        if not b:
                            break
                        fo.write(b)
                        done += len(b)
                        progress((done, total, c.rel))
                os.replace(part, dst)
            except BaseException:
                try:
                    os.remove(part)
                except OSError:
                    pass
                raise


# El Shell de Windows hace la copia por MTP (como al arrastrar en el Explorador). CopyHere no espera: el archivo
# está copiado cuando ya aparece en la consola y el Shell ha soltado el de origen (se puede abrir en exclusiva).
_PS = r"""
param([string]$job)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
function SdSay($s) { [Console]::Out.WriteLine($s); [Console]::Out.Flush() }
$j = Get-Content -LiteralPath $job -Raw -Encoding UTF8 | ConvertFrom-Json
$sh = New-Object -ComObject Shell.Application
$dev = $null
foreach ($d in $sh.NameSpace(17).Items()) { if ($d.Path -eq $j.device) { $dev = $d } }
if (-not $dev) { SdSay "ERR`tdevice"; exit 2 }
$root = $null
foreach ($s in $dev.GetFolder.Items()) { if ($s.Name -eq $j.storage) { $root = $s.GetFolder } }
if (-not $root) { SdSay "ERR`tstorage"; exit 2 }
$FLAGS = 4 + 16 + 512 + 1024   # sin ventana de progreso, sí a todo, crear carpetas, sin ventanas de error

function SdFind($f, $name) {
  $it = $null
  try { $it = $f.ParseName($name) } catch {}
  if ($it) { return $it }
  foreach ($x in $f.Items()) {
    $fn = $null
    try { $fn = $x.ExtendedProperty('System.FileName') } catch {}
    if ($fn -eq $name -or $x.Name -eq $name) { return $x }
  }
  return $null
}
function SdSub($f, $name, $make) {
  $it = SdFind $f $name
  if (-not $it -and $make) {
    $f.NewFolder($name)
    for ($k = 0; $k -lt 100 -and -not $it; $k++) { Start-Sleep -Milliseconds 100; $it = SdFind $f $name }
  }
  if ($it -and $it.IsFolder) { return $it.GetFolder }
  return $null
}
function SdDir($rel, $make) {
  $f = $root
  foreach ($p in ($rel -split '/')) { if ($p -eq '') { continue }; $f = SdSub $f $p $make; if (-not $f) { return $null } }
  return $f
}
function SdSize($it) { try { $n = $it.ExtendedProperty('System.Size'); if ($null -ne $n) { return [int64]$n } } catch {}; return [int64]-1 }
function SdFree($p) { try { $s = [IO.File]::Open($p, 'Open', 'Read', 'None'); $s.Close(); return $true } catch { return $false } }
function SdSplit($rel) { $i = $rel.LastIndexOf('/'); if ($i -lt 0) { return @('', $rel) }; return @($rel.Substring(0, $i), $rel.Substring($i + 1)) }
function SdWait($dir, $name, $src, $size) {
  $limit = (Get-Date).AddSeconds(300 + $size / 1MB)
  while ($true) {
    $it = SdFind $dir $name
    if ($it -and (SdFree $src)) {
      $n = SdSize $it
      if ($n -lt 0 -or $n -eq $size) { return $true }
    }
    if ((Get-Date) -gt $limit) { return $false }
    Start-Sleep -Milliseconds 500
  }
}

if ($j.mode -eq 'sizes') {
  foreach ($rel in $j.rels) {
    $a = SdSplit $rel
    $d = SdDir $a[0] $false
    if ($d) { $it = SdFind $d $a[1]; if ($it -and -not $it.IsFolder) { SdSay ("SIZE`t" + $rel + "`t" + (SdSize $it)) } }
  }
} elseif ($j.mode -eq 'read') {
  $a = SdSplit $j.rel
  $d = SdDir $a[0] $false
  $it = $null
  if ($d) { $it = SdFind $d $a[1] }
  if ($it -and -not $it.IsFolder) {
    $t = $sh.NameSpace($j.tmp)
    $t.CopyHere($it, $FLAGS)
    $p = Join-Path $j.tmp $a[1]
    $limit = (Get-Date).AddSeconds(60)
    while (-not ((Test-Path -LiteralPath $p) -and (SdFree $p)) -and (Get-Date) -lt $limit) { Start-Sleep -Milliseconds 200 }
    if (Test-Path -LiteralPath $p) { SdSay ("READ`t" + $p) }
  }
} else {
  foreach ($c in $j.files) {
    $a = SdSplit $c.rel
    $d = SdDir $a[0] $true
    if (-not $d) { SdSay ("ERR`tmkdir`t" + $a[0]); exit 3 }
    SdSay ("FILE`t" + $c.rel)
    $sf = $sh.NameSpace([IO.Path]::GetDirectoryName($c.src))
    $si = $sf.ParseName([IO.Path]::GetFileName($c.src))
    if (-not $si) { SdSay ("ERR`tsource`t" + $c.src); exit 3 }
    $d.CopyHere($si, $FLAGS)
    if (-not (SdWait $d $a[1] $c.src ([int64]$c.size))) { SdSay ("ERR`ttimeout`t" + $c.rel); exit 4 }
    SdSay ("OK`t" + $c.rel)
  }
}
SdSay "DONE"
"""


class MtpSd:
    """La consola por MTP, con el Shell de Windows (PowerShell)."""

    def __init__(self, device: str, storage: str, staging: str):
        self.device, self.storage, self.staging = device, storage, staging

    def _run(self, job: dict, on_line=None, cancelled=lambda: False) -> list[str]:
        if sys.platform != "win32":
            raise RuntimeError("MTP: solo en Windows")
        tmp = tempfile.mkdtemp(prefix="lsm-tosd-")
        try:
            script = os.path.join(tmp, "mtp.ps1")
            with open(script, "w", encoding="utf-8-sig") as fh:
                fh.write(_PS)
            jpath = os.path.join(tmp, "job.json")
            job = dict(job, device=self.device, storage=self.storage)
            with open(jpath, "w", encoding="utf-8") as fh:
                json.dump(job, fh, ensure_ascii=False)
            proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Sta", "-ExecutionPolicy",
                                     "Bypass", "-File", script, "-job", jpath],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            lines: queue.Queue = queue.Queue()

            def reader():
                for raw in proc.stdout:
                    lines.put(raw.decode("utf-8", "replace").rstrip("\r\n"))
                lines.put(None)
            threading.Thread(target=reader, daemon=True).start()
            out = []
            while True:
                if cancelled():
                    proc.kill()
                    raise Cancelled()
                try:
                    line = lines.get(timeout=0.5)
                except queue.Empty:
                    if on_line:
                        on_line(None)                           # (para el progreso estimado)
                    continue
                if line is None:
                    break
                out.append(line)
                if line.startswith("ERR\t"):
                    proc.wait()
                    raise RuntimeError("MTP: " + line[4:].replace("\t", " "))
                if on_line:
                    on_line(line)
            proc.wait()
            if "DONE" not in out:
                err = proc.stderr.read().decode("utf-8", "replace").strip().splitlines()
                raise RuntimeError("MTP: " + (err[-1] if err else "PowerShell"))
            return out
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def sizes(self, rels: list[str], cancelled=lambda: False) -> dict[str, int]:
        out = {}
        for line in self._run({"mode": "sizes", "rels": rels}, cancelled=cancelled):
            if line.startswith("SIZE\t"):
                _t, rel, n = line.split("\t")
                out[rel] = int(n)
        return out

    def read(self, rel: str, limit: int = 1 << 20) -> bytes | None:
        tmp = tempfile.mkdtemp(prefix="lsm-tosd-read-")
        try:
            for line in self._run({"mode": "read", "rel": rel, "tmp": tmp}):
                if line.startswith("READ\t"):
                    with open(line[5:], "rb") as fh:
                        return fh.read(limit)
        except (OSError, RuntimeError):
            return None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return None

    def _stage(self, copies: list[Copy]) -> list[dict]:
        """CopyHere no cambia nombres: cada archivo, con su nombre de la SD, en una carpeta propia (enlace duro, al
        lado de SALIDA: no ocupa; si no se puede, copia)."""
        files = []
        for i, c in enumerate(copies):
            d = os.path.join(self.staging, str(i))
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, c.rel.rsplit("/", 1)[-1])
            if os.path.basename(c.src) == os.path.basename(p):
                p = c.src                                        # mismo nombre: tal cual
            else:
                try:
                    os.link(c.src, p)
                except OSError:
                    shutil.copy2(c.src, p)
            files.append({"src": os.path.abspath(p), "rel": c.rel, "size": c.size})
        return files

    def copy(self, copies: list[Copy], progress, cancelled) -> None:
        total = sum(c.size for c in copies)
        sizes = {c.rel: c.size for c in copies}
        state = {"done": 0, "cur": None, "t": time.monotonic(), "speed": 0.0, "t0": time.monotonic()}

        def on_line(line):
            now = time.monotonic()
            if line and line.startswith("FILE\t"):
                state["cur"], state["t"] = line[5:], now
            elif line and line.startswith("OK\t"):
                state["done"] += sizes.get(line[3:], 0)
                state["cur"] = None
                el = now - state["t0"]
                state["speed"] = state["done"] / el if el > 0 else 0.0
            cur = state["cur"]
            est = 0
            if cur:                                              # lo que va del archivo en curso, estimado
                est = min(int((now - state["t"]) * state["speed"]), int(sizes.get(cur, 0) * 0.98))
            progress((state["done"] + est, total, cur or ""))
        shutil.rmtree(self.staging, ignore_errors=True)
        try:
            self._run({"mode": "copy", "files": self._stage(copies)}, on_line, cancelled)
        finally:
            shutil.rmtree(self.staging, ignore_errors=True)


class WpdSd:
    """La consola por MTP con WPD (wpd.py): sin ventanas de Windows y con el progreso exacto."""

    def __init__(self, target: tosd.Target):
        from . import wpd
        self.target = target
        self.w = wpd.Wpd(target.device, target.storage)

    def sizes(self, rels: list[str], cancelled=lambda: False) -> dict[str, int]:
        out = {}
        for r in rels:
            if cancelled():
                raise Cancelled()
            oid = self.w.find(r)
            if oid:
                n = self.w.size_of(oid)
                if n is not None:
                    out[r] = n
        return out

    def read(self, rel: str, limit: int = 1 << 20) -> bytes | None:
        try:
            return self.w.get(rel, limit)
        except Exception:  # noqa: BLE001
            return None

    def copy(self, copies: list[Copy], progress, cancelled) -> None:
        total = sum(c.size for c in copies)
        done = [0]
        try:
            for c in copies:
                def on_bytes(n, rel=c.rel):
                    done[0] += n
                    progress((done[0], total, rel))
                self.w.put(c.src, c.rel, on_bytes, cancelled)
        finally:
            self.w.close()

    def close(self) -> None:
        self.w.close()


def open_sd(target: tosd.Target, staging: str):
    """La tarjeta en el lector; la consola por MTP con WPD o, si WPD no va en este Windows, con el Shell."""
    if target.kind == "card":
        return CardSd(target.path)
    if sys.platform == "win32":
        try:
            return WpdSd(target)
        except Exception as e:  # noqa: BLE001
            from .. import log
            log.warn("MTP con WPD no disponible (%s): se usa el Shell de Windows", e)
    return MtpSd(target.device, target.storage, staging)


# ============================================================================ preparar y pasar
@dataclass
class Plan:
    target: tosd.Target
    copies: list[Copy] = field(default_factory=list)        # lo que se copia
    already: int = 0                                         # archivos que ya están (mismo tamaño): se saltan
    replace: list[str] = field(default_factory=list)         # están con otro tamaño: se reemplazan
    in_donor: list[str] = field(default_factory=list)        # juegos puestos en un donante: no se tocan
    too_big: list[str] = field(default_factory=list)         # FAT32: pasan de 4 GiB
    need: int = 0                                            # bytes que hacen falta
    games: int = 0
    notes: list[str] = field(default_factory=list)           # avisos (un NUP que no se ha podido preparar…)

    @property
    def fits(self) -> bool:
        return self.target.free is None or self.need <= self.target.free

    @property
    def bytes(self) -> int:
        return sum(c.size for c in self.copies)


def layered_home(sd) -> str | None:
    """La carpeta (relativa a la SD) del juego que está puesto en un donante, si hay uno."""
    data = sd.read(STATE)
    if not data:
        return None
    for line in data.decode("utf-8", "replace").splitlines():
        k, _sep, v = line.partition("\t")
        if k == "home" and v.strip():
            v = v.strip().replace("\\", "/")
            if v.lower().startswith("sdmc:"):
                v = v[5:]
            return v.strip("/")
    return None


def prepare(target: tosd.Target, selection, staging: str, cancelled=lambda: False, launcher: str = tosd.FOR_NL,
            covers: bool = True) -> Plan:
    """selection: [(SalidaGame, [Entry])] -> lo que hay que copiar para ese lanzador, comparado con lo que ya hay
    en la SD."""
    sd = open_sd(target, staging)
    plan = Plan(target)
    nl_dir = tosd.NL_GAMES_DEFAULT
    if launcher == tosd.FOR_NL and any(not e.root or e.key in tosd.NUP_KEYS or e.key == tosd.DIR_RAW
                                       for _g, es in selection for e in es):
        data = sd.read(tosd.SD_NLAUNCHER + "/menu.cfg")
        if data:
            nl_dir = tosd.nl_games_from_cfg(data.decode("utf-8", "replace"))
    home = layered_home(sd)
    seen: set[str] = set()
    gen_root = os.path.join(staging, "gen")
    for g, entries in selection:
        if cancelled():
            raise Cancelled()
        cs = game_copies(g, entries, launcher, nl_dir, gen_root, covers, plan.notes)
        if home and any(c.rel.lower() == home.lower() or c.rel.lower().startswith(home.lower() + "/") for c in cs):
            plan.in_donor.append(g.title)
            continue
        cs = [c for c in cs if c.rel.lower() not in seen]
        seen.update(c.rel.lower() for c in cs)
        if cs:
            plan.games += 1
        plan.copies += cs
    if target.kind == "card" and target.fs == "FAT32":
        plan.too_big = [c.rel for c in plan.copies if c.size > FAT32_MAX]
    try:
        have = sd.sizes([c.rel for c in plan.copies], cancelled)
    finally:
        if hasattr(sd, "close"):
            sd.close()
    keep = []
    for c in plan.copies:
        old = have.get(c.rel)
        if old == c.size:
            plan.already += 1
            continue
        if old is not None:
            plan.replace.append(c.rel)
        plan.need += c.size - (old or 0)
        keep.append(c)
    plan.copies = keep
    return plan


def execute(plan: Plan, staging: str, progress=None, cancelled=lambda: False) -> Plan:
    progress = progress or (lambda p: None)
    if plan.copies:
        sd = open_sd(plan.target, staging)
        sd.copy(plan.copies, lambda p: progress(p + (PHASE,)), cancelled)
    return plan
