"""Lanzadores en la SD: qué versión de N Launcher y de NX2-Flow hay en la tarjeta, cuál es la última publicada en
GitHub y, si hay una más nueva, sus archivos listos para copiar a la SD.

    N Launcher   /switch/n-launcher/n-launcher.nro   (davidkalil10/n-launcher: update.ini de la última release
                                                        con versión, tamaño y SHA-256; un solo archivo)
    NX2-Flow     /switch/nx2-flow/nx2-flow.nro       (Olmectron/nx2-flow: nx2-flow-<versión>.zip, que se copia
                                                        entero a la raíz de la SD: menú, cargador y standin.nso)

La versión instalada es la del NACP del NRO (la «versión» de su ficha), como la ve el menú de homebrew.
Solo versiones oficiales, con una excepción: NX2-Flow necesita al menos la 0.9.0 (antes no lee los NUP preparados,
[NUP][LZ4B][NX2-FLOW]: el NUP con su código y un mapa, para LayeredFS sin desempaquetar), que hoy es una pre-release. Si la SD tiene una anterior (o ninguna) y aún
no hay una oficial 0.9.0 o posterior, se ofrece esa 0.9.0; a partir de ahí, solo las oficiales nuevas.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import zipfile
from dataclasses import dataclass, field

from ..i18n import N_, tr

NL_REPO = "davidkalil10/n-launcher"
NX2_REPO = "Olmectron/nx2-flow"
NL_MANIFEST = f"https://github.com/{NL_REPO}/releases/latest/download/update.ini"
NX2_RELEASES = f"https://api.github.com/repos/{NX2_REPO}/releases?per_page=20"
NRO_READ_LIMIT = 128 << 20
NX2_MIN = "0.9.0"                  # la mínima de NX2-Flow para los NUP preparados


@dataclass
class Release:
    version: str
    url: str
    size: int = 0
    sha256: str = ""
    page: str = ""


@dataclass
class Launcher:
    key: str                         # "nlauncher" | "nx2flow"
    name: str                        # «N Launcher» | «NX2-Flow»
    nro: str                         # su NRO en la SD
    installed: str | None = None     # versión en la SD (None: no está)
    stable: Release | None = None    # la última versión oficial
    base: Release | None = None      # NX2-Flow: la 0.9.0 (pre-release), la mínima para los NUP preparados
    error: str = ""                  # no se pudo mirar en GitHub

    def newer(self) -> list[Release]:
        """Lo que se ofrece: la oficial si es más nueva que la de la SD (o si no está); y si la SD tiene menos de la
        mínima y no hay oficial que llegue, la mínima."""
        have = vkey(self.installed) if self.installed and self.installed != "?" else None
        r = self.stable
        if self.base and (have is None or have < vkey(self.base.version)) and \
                not (r and vkey(r.version) >= vkey(self.base.version)):
            return [self.base]
        return [r] if r and (have is None or vkey(r.version) > have) else []


# El formato recomendado para cada lanzador (lo enseñan Extraer, Crear y Convertir, y Lanzadores, en naranja)
RECOMMENDED = {
    "nlauncher": N_("Carpeta N Launcher"),
    "nx2flow": "NUP LZ4B",                       # (al pasarlo a la SD para NX2-Flow, se deja preparado)
}


def recommended_line(key: str) -> str:
    name = "N Launcher" if key == "nlauncher" else "NX2-Flow"
    return tr("El formato recomendado para {name} es: {fmt}", name=name, fmt=tr(RECOMMENDED[key]))


LAUNCHERS = [
    Launcher("nlauncher", "N Launcher", "switch/n-launcher/n-launcher.nro"),
    Launcher("nx2flow", "NX2-Flow", "switch/nx2-flow/nx2-flow.nro"),
]


def vkey(v: str) -> tuple:
    """«0.9.1» -> (0, 9, 1) para comparar; lo que no sea número, al final."""
    nums = [int(x) for x in re.findall(r"\d+", v or "")]
    return tuple(nums) or (-1,)


def nro_version(data: bytes) -> str | None:
    """La versión del NACP de un NRO (en su ASET, justo detrás de la imagen)."""
    if len(data) < 0x20 or data[0x10:0x14] != b"NRO0":
        return None
    image = struct.unpack_from("<I", data, 0x18)[0]
    if image + 0x28 > len(data) or data[image:image + 4] != b"ASET":
        return None
    off, size = struct.unpack_from("<QQ", data, image + 0x18)
    nacp = data[image + off:image + off + size]
    if len(nacp) < 0x3070:
        return None
    v = nacp[0x3060:0x3070].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
    return v or None


def installed_versions(sd) -> list[Launcher]:
    """Lo que hay en la SD (sd: CardSd, WpdSd o MtpSd de sdcopy)."""
    out = []
    for la in LAUNCHERS:
        la = Launcher(la.key, la.name, la.nro)
        data = sd.read(la.nro, NRO_READ_LIMIT)
        la.installed = nro_version(data) if data else None
        if data and not la.installed:
            la.installed = "?"
        out.append(la)
    return out


def _ini(text: str) -> dict:
    return {k.strip(): v.strip() for k, _s, v in (ln.partition("=") for ln in text.splitlines()) if _s}


def latest_nlauncher(get) -> Release:
    """La última de N Launcher, de su update.ini (el mismo que usa su actualizador)."""
    m = _ini(get(NL_MANIFEST).decode("utf-8", "replace"))
    v, asset = m.get("version", ""), m.get("asset", "n-launcher.nro")
    if not re.fullmatch(r"\d+\.\d+\.\d+", v) or "/" in asset or "\\" in asset:
        raise ValueError(tr("La información de la versión de {name} no es válida.", name="N Launcher"))
    return Release(v, f"https://github.com/{NL_REPO}/releases/download/v{v}/{asset}", int(m.get("size", 0) or 0),
                   m.get("sha256", "").lower(), f"https://github.com/{NL_REPO}/releases/tag/v{v}")


def _nx2_asset(r: dict) -> Release | None:
    asset = next((a for a in r.get("assets", [])
                  if re.fullmatch(r"nx2-flow-v?[\d.]+[^/]*\.zip", a.get("name", ""), re.I)
                  and "switch1" not in a["name"].lower()), None)
    if not asset:
        return None
    digest = (asset.get("digest") or "")
    return Release(r.get("tag_name", "").lstrip("vV"), asset["browser_download_url"], int(asset.get("size", 0)),
                   digest[7:].lower() if digest.startswith("sha256:") else "", r.get("html_url", ""))


def latest_nx2flow(get) -> tuple[Release | None, Release | None]:
    """(la última oficial de NX2-Flow, la 0.9.0 —la mínima para los NUP preparados—): sus zip para la
    Switch 2. Las demás pre-release no se tienen en cuenta."""
    rels = json.loads(get(NX2_RELEASES, {"Accept": "application/vnd.github+json"}).decode("utf-8", "replace"))
    best = base = None
    for r in rels:
        if r.get("draft"):
            continue
        rel = _nx2_asset(r)
        if not rel:
            continue
        if not r.get("prerelease"):
            if best is None or vkey(rel.version) > vkey(best.version):
                best = rel
        if vkey(rel.version) == vkey(NX2_MIN):
            base = rel
    return best, base


def check_online(launchers: list[Launcher], get) -> list[Launcher]:
    """Completa cada lanzador con lo publicado en GitHub. get(url, headers=None) -> bytes."""
    for la in launchers:
        try:
            if la.key == "nlauncher":
                la.stable = latest_nlauncher(get)
            else:
                la.stable, la.base = latest_nx2flow(get)
        except Exception as e:  # noqa: BLE001
            la.error = str(e) or e.__class__.__name__
    return launchers


def download(rel: Release, get, folder: str) -> str:
    """Descarga la versión a folder/ y comprueba su tamaño y su SHA-256 (si se conocen)."""
    os.makedirs(folder, exist_ok=True)
    data = get(rel.url)
    if rel.size and len(data) != rel.size:
        raise ValueError(tr("La descarga no está completa ({a} bytes en vez de {b}).", a=len(data), b=rel.size))
    if rel.sha256 and hashlib.sha256(data).hexdigest() != rel.sha256:
        raise ValueError(tr("La descarga no coincide con la publicada (SHA-256)."))
    path = os.path.join(folder, os.path.basename(rel.url.split("?")[0]))
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def files_to_install(la: Launcher, downloaded: str, folder: str) -> list[tuple[str, str]]:
    """[(archivo del PC, su sitio en la SD)]. N Launcher: su NRO. NX2-Flow: todo su zip, tal cual, a la raíz."""
    if la.key == "nlauncher":
        if nro_version(open(downloaded, "rb").read()) is None:
            raise ValueError(tr("El archivo descargado no es un NRO válido."))
        return [(downloaded, la.nro)]
    out_dir = os.path.join(folder, "zip")
    shutil.rmtree(out_dir, ignore_errors=True)
    out = []
    with zipfile.ZipFile(downloaded) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name.startswith("/") or ".." in name.split("/"):
                continue
            dst = os.path.join(out_dir, *name.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(info) as fi, open(dst, "wb") as fo:
                shutil.copyfileobj(fi, fo)
            out.append((dst, name))
    tops = {rel.split("/", 1)[0] for _p, rel in out}
    if not any(rel.lower() == la.nro for _p, rel in out) and len(tops) == 1 and all("/" in r for _p, r in out):
        out = [(p, rel.split("/", 1)[1]) for p, rel in out]      # (el zip con una carpeta delante: sin ella)
    if not any(rel.lower() == la.nro for _p, rel in out):
        raise ValueError(tr("El zip de {name} no trae {path}.", name=la.name, path="/" + la.nro))
    return out
