"""Las claves del usuario: SIEMPRE en la carpeta KEYS junto al programa (KEYS\\prod.keys y, si hace falta,
KEYS\\title.keys). Se leen al convertir; nunca se copian ni salen del PC."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from ...i18n import tr
from . import Nx1Error

KEYS_DIR = "KEYS"
PROD = "prod.keys"
TITLE = "title.keys"
_LINE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*=\s*([0-9A-Fa-f]+)\s*$")
KAEK_KINDS = ("application", "ocean", "system")

# índice de clave maestra (la generación de claves del NCA, menos 1) -> firmware que la trajo
FIRMWARE = {0: "1.0.0", 1: "3.0.0", 2: "3.0.1", 3: "4.0.0", 4: "5.0.0", 5: "6.0.0", 6: "6.2.0", 7: "7.0.0",
            8: "8.1.0", 9: "9.0.0", 10: "9.1.0", 11: "12.1.0", 12: "13.0.0", 13: "14.0.0", 14: "15.0.0",
            15: "16.0.0", 16: "17.0.0", 17: "18.0.0", 18: "19.0.0"}


def keys_dir(site: str) -> str:
    return os.path.join(site, KEYS_DIR)


def find(site: str, name: str = PROD) -> str | None:
    """El archivo de claves en KEYS/, aunque Windows le haya dejado un «.txt» escondido o cambie mayúsculas."""
    d = keys_dir(site)
    try:
        entries = os.listdir(d)
    except OSError:
        return None
    for want in (name, name + ".txt"):
        for e in entries:
            if e.lower() == want and os.path.isfile(os.path.join(d, e)):
                return os.path.join(d, e)
    return None


def signature(site: str) -> tuple:
    """Lo que cambia si se pone, se quita o se sustituye un archivo de claves (para detectarlo solo)."""
    out = []
    for name in (PROD, TITLE):
        p = find(site, name)
        try:
            st = os.stat(p) if p else None
        except OSError:
            st = None
        out.append((p, st.st_size, st.st_mtime_ns) if st else None)
    return tuple(out)


def parse(text: str) -> dict[str, bytes]:
    out = {}
    for line in text.splitlines():
        m = _LINE.match(line)
        if m and len(m.group(2)) % 2 == 0:
            out[m.group(1).lower()] = bytes.fromhex(m.group(2))
    return out


@dataclass
class Keys:
    header_key: bytes
    kaek: dict[tuple[int, int], bytes] = field(default_factory=dict)   # (tipo, generación) -> clave
    titlekek: dict[int, bytes] = field(default_factory=dict)
    titlekeys: dict[bytes, bytes] = field(default_factory=dict)       # rights id -> title key (cifrada)

    def area_key(self, kind: int, gen: int) -> bytes:
        k = self.kaek.get((kind, gen))
        if k is None:
            raise Nx1Error(need_newer(gen))
        return k

    def title_kek(self, gen: int) -> bytes:
        k = self.titlekek.get(gen)
        if k is None:
            raise Nx1Error(need_newer(gen))
        return k

    def max_generation(self) -> int:
        return max([g for _k, g in self.kaek] + [-1])


def need_newer(idx: int) -> str:
    fw = FIRMWARE.get(idx)
    if fw:
        return tr("Este juego necesita claves más nuevas (las del firmware {fw} o superior): actualiza "
                  "KEYS\\prod.keys.", fw=fw)
    return tr("Este juego necesita claves más nuevas (clave maestra {n}): actualiza KEYS\\prod.keys.",
              n=f"{idx:02x}")


def status(site: str) -> tuple[bool, str]:
    """(¿hay claves?, texto para la pestaña)."""
    if not find(site):
        return False, tr("No hay claves: pon el prod.keys de tu Switch 1 (no el de Switch 2) en {path}",
                         path=os.path.join(keys_dir(site), ""))
    try:
        k = load(site)
    except Nx1Error as e:
        return False, str(e)
    fw = FIRMWARE.get(k.max_generation())
    extra = (" · " + tr("{n} title keys", n=len(k.titlekeys))) if k.titlekeys else ""
    return True, (tr("Claves de Switch 1 listas (hasta firmware {fw})", fw=fw) if fw else tr("Claves de Switch 1 listas")) + extra


def load(site: str) -> Keys:
    d = keys_dir(site)
    p = find(site)
    if not p:
        raise Nx1Error(tr("No hay claves: pon el prod.keys de tu Switch 1 (no el de Switch 2) en {path}",
                          path=os.path.join(d, "")))
    with open(p, encoding="utf-8", errors="replace") as fh:
        raw = parse(fh.read())
    hk = raw.get("header_key")
    if not hk or len(hk) != 32:
        raise Nx1Error(tr("KEYS\\prod.keys no tiene «header_key»: no parece un prod.keys completo."))
    k = Keys(header_key=hk)
    for name, val in raw.items():
        m = re.match(r"key_area_key_(application|ocean|system)_([0-9a-f]{2})$", name)
        if m and len(val) == 16:
            k.kaek[(KAEK_KINDS.index(m.group(1)), int(m.group(2), 16))] = val
        m = re.match(r"titlekek_([0-9a-f]{2})$", name)
        if m and len(val) == 16:
            k.titlekek[int(m.group(1), 16)] = val
    if not k.kaek:
        raise Nx1Error(tr("KEYS\\prod.keys no tiene las claves «key_area_key_…»: no parece un prod.keys completo."))
    t = find(site, TITLE)
    if t:
        with open(t, encoding="utf-8", errors="replace") as fh:
            for rid, val in parse(fh.read()).items():
                if len(rid) == 32 and len(val) == 16:
                    k.titlekeys[bytes.fromhex(rid)] = val
    return k
