"""TUNEADOS/[TID]/info.txt + icon.jpg: lo que hará falta al publicar, sin reprocesar el juego.

    TITLE_ID: 0400D1D02399A000
    NOMBRE: The Duskbloods Network Test Ver.
    CONTENIDO: [GAME + UPDATE v131072 + DLCs]
    ...
    ---
    [FILES]              The Duskbloods … [RAW]/        12.4 GiB
    [NUP][RAW]           The Duskbloods … [RAW].nup     12.4 GiB

La cabecera (CLAVE: valor) se escribe al preparar desde un dump o NUP; la lista de abajo se rehace
cada vez mirando lo que hay de verdad en la carpeta (si luego se añade ZSTD o LZ4B, se actualiza).
Solo se prepara lo que lleva el juego base: [GAME], [GAME + UPDATE vX], [GAME + DLCs] y
[GAME + UPDATE vX + DLCs].
"""
from __future__ import annotations

import datetime
import os

from . import format as F

INFO_NAME = "info.txt"
ICON_NAME = "icon.jpg"
SEP = "---"


def content_label(pkgs) -> str:
    """[GAME] · [GAME + UPDATE v131072] · [GAME + DLCs] · [GAME + UPDATE v131072 + DLCs].
    Con varias updates, la más alta (la que se juega); todas van en UPDATES."""
    kinds = [int(p.kind) for p in pkgs]
    parts = ["GAME"] if int(F.Kind.BASE) in kinds else []
    ups = [p.version for p in pkgs if int(p.kind) == int(F.Kind.UPDATE)]
    if ups:
        parts.append(f"UPDATE v{max(ups)}")
    if any(k in (int(F.Kind.ADDON), int(F.Kind.ADDON_UPDATE)) for k in kinds):
        parts.append("DLCs")
    return "[" + " + ".join(parts) + "]"


def _human(n: int) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024
    return str(n)


def _size(path: str) -> int:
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


def _listing(root: str, title_id: str) -> list[str]:
    """Lo preparado de verdad: cada [TID][…] y lo que contiene, con su tamaño."""
    prefix = f"[{title_id}]"
    rows = []
    for d in sorted(os.listdir(root)):
        full = os.path.join(root, d)
        if d.startswith(".") or not os.path.isdir(full):
            continue
        tag = d[len(prefix):] if d.startswith(prefix) else d
        for item in sorted(os.listdir(full)):
            p = os.path.join(full, item)
            rows.append((tag, item + ("/" if os.path.isdir(p) else ""), _human(_size(p))))
    if not rows:
        return []
    w1 = max(len(r[0]) for r in rows) + 2
    w2 = max(len(r[1]) for r in rows) + 2
    return [f"{t:<{w1}}{n:<{w2}}{s}" for t, n, s in rows]


def read_header(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if line == SEP:
                    break
                if ": " in line:
                    k, v = line.split(": ", 1)
                    out[k] = v
    except OSError:
        pass
    return out


def write_info(root: str, title_id: str, header: dict[str, str] | None = None,
               icon: bytes | None = None) -> str:
    """Escribe TUNEADOS/[TID]/info.txt (y icon.jpg si se da). header=None: conserva la cabecera que
    ya hubiera y solo rehace la lista (p. ej. tras añadir un LZ4B desde Herramientas)."""
    path = os.path.join(root, INFO_NAME)
    head = dict(header) if header is not None else read_header(path)
    if not head:
        head = {"TITLE_ID": title_id}
    lines = [f"{k}: {v}" for k, v in head.items()]
    lines += [SEP] + _listing(root, title_id)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    if icon:
        ip = os.path.join(root, ICON_NAME)
        if os.path.exists(ip):
            os.remove(ip)               # por si era un enlace duro: nunca escribir a través de él
        with open(ip, "wb") as fh:
            fh.write(icon)
    return path


def info_header(title_id: str, pkgs, app, build_id: bytes | None, raw_size: int) -> dict[str, str]:
    """Cabecera de info.txt a partir del dump (paquetes) y de los metadatos editados."""
    ups = sorted(p.version for p in pkgs if int(p.kind) == int(F.Kind.UPDATE))
    dlcs = sorted(f"{p.title_id:016X}" for p in pkgs if int(p.kind) in (int(F.Kind.ADDON), int(F.Kind.ADDON_UPDATE)))
    base = next((f"{p.title_id:016X}" for p in pkgs if int(p.kind) == int(F.Kind.BASE)), "")
    from .nx2flow import console_name, pkgs_kind
    try:
        consola = console_name(pkgs_kind(pkgs, int(title_id, 16)))
    except ValueError:
        consola = console_name(pkgs_kind(pkgs))
    return {
        "TITLE_ID": title_id,
        "NOMBRE": app.title or "",
        "CONSOLA": consola,
        "CONTENIDO": content_label(pkgs),
        "VERSION_VISIBLE": app.display_version or "",
        "EDITOR": app.publisher or "",
        "BUILD_ID": build_id.rstrip(b"\0").hex().upper() if build_id else "",
        "BASE": base,
        "UPDATES": ", ".join(f"v{v}" for v in ups) or "—",
        "DLC": ", ".join(dlcs) or "—",
        "TAMAÑO_RAW": _human(raw_size),
        "PREPARADO": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
