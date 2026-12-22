"""Búsqueda de metadatos en línea (sin Qt).

Orden que usa la app:
  1. El propio dump (control.nacp / icono junto al dump)  -> sources.auto_metadata
  2. Nintendo eShop Europa:
       a) por Title ID: ec.nintendo.com/apps/<TID>/<PAÍS> redirige a la ficha de la tienda,
          cuya URL lleva el NSUID; con él se pide la ficha al buscador de la eShop.
       b) por nombre: el buscador público de la eShop europea (el que usa la web).
     Devuelve título, editor, imagen cuadrada (sirve de icono) y banner 2:1.
  3. Otras fuentes, solo si Nintendo no da nada:
       - titledb (blawar/titledb): por Title ID; icono y banner del CDN de la eShop.
       - SteamGridDB: por nombre; iconos y portadas cuadradas (necesita clave del usuario).
Todo con urllib (sin dependencias extra). Los errores de red se devuelven como avisos.
"""
from __future__ import annotations

import gzip
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from ..i18n import tr
from collections.abc import Callable
from dataclasses import dataclass, field

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NUPStudio/0.2.0"
TIMEOUT = 20
EU_SEARCH = "https://searching.nintendo-europe.com/{lang}/select"
APPS_REDIRECT = "https://ec.nintendo.com/apps/{tid}/{country}"
TITLEDB_RAW = "https://raw.githubusercontent.com/blawar/titledb/master/{region}.json"
SGDB = "https://www.steamgriddb.com/api/v2"


@dataclass
class Candidate:
    source: str                    # "Nintendo", "titledb", "SteamGridDB", "Manual"
    title: str = ""
    publisher: str = ""
    release: str = ""
    nsuid: str = ""
    title_id: str = ""
    platform: str = ""
    icon_url: str = ""             # imagen cuadrada (icono)
    banner_url: str = ""           # imagen apaisada 2:1 / 16:9
    extra_images: list[str] = field(default_factory=list)
    exact: bool = False            # encontrado por Title ID (no por nombre)

    def images(self) -> list[tuple[str, str]]:
        out = []
        if self.icon_url:
            out.append((tr("Icono"), self.icon_url))
        if self.banner_url:
            out.append((tr("Banner"), self.banner_url))
        out += [(tr("Imagen"), u) for u in self.extra_images if u not in (self.icon_url, self.banner_url)]
        return out


@dataclass
class SearchResult:
    candidates: list[Candidate] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --- HTTP ---------------------------------------------------------------------
def _req(url: str, headers: dict | None = None) -> urllib.request.Request:
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"}
    h.update(headers or {})
    return urllib.request.Request(url, headers=h)


def _read(resp) -> bytes:
    data = resp.read()
    if resp.headers.get("Content-Encoding") == "gzip":
        data = gzip.decompress(data)
    return data


def http_get(url: str, headers: dict | None = None, timeout: int = TIMEOUT) -> bytes:
    with urllib.request.urlopen(_req(url, headers), timeout=timeout) as r:
        return _read(r)


def http_json(url: str, headers: dict | None = None):
    return json.loads(http_get(url, headers).decode("utf-8", "replace"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _final_url(url: str, max_hops: int = 6) -> str:
    """Sigue redirecciones a mano y devuelve la última URL (sin descargar páginas grandes)."""
    opener = urllib.request.build_opener(_NoRedirect)
    for _ in range(max_hops):
        try:
            with opener.open(_req(url), timeout=TIMEOUT) as r:
                return r.geturl()
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location")
            if e.code in (301, 302, 303, 307, 308) and loc:
                url = urllib.parse.urljoin(url, loc)
                continue
            raise
    return url


def fetch_image(url: str) -> bytes:
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    data = http_get(url, {"Accept": "image/*"})
    if not (data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or data[:3] == b"GIF"):
        raise ValueError(tr("El enlace no devuelve una imagen (JPEG/PNG/WebP)"))
    return data


# --- Nintendo eShop Europa ------------------------------------------------------
def _abs(u: str | None) -> str:
    if not u:
        return ""
    return "https:" + u if u.startswith("//") else u


def _eu_doc_to_candidate(d: dict, exact: bool = False, tid: str = "") -> Candidate:
    nsuid = d.get("nsuid_txt") or []
    systems = d.get("system_names_txt") or d.get("playable_on_txt") or []
    return Candidate(
        source="Nintendo",
        title=d.get("title") or "",
        publisher=d.get("publisher") or "",
        release=(d.get("dates_released_dts") or [""])[0][:10] if d.get("dates_released_dts") else
                (d.get("pretty_date_s") or ""),
        nsuid=nsuid[0] if nsuid else "",
        title_id=tid,
        platform=", ".join(systems) if isinstance(systems, list) else str(systems),
        icon_url=_abs(d.get("image_url_sq_s")),
        banner_url=_abs(d.get("image_url_h2x1_s")),
        extra_images=[_abs(u) for u in (d.get("image_url"), d.get("wishlist_email_square_image_url_s"),
                                        d.get("gift_finder_detail_page_image_url_s")) if u],
        exact=exact,
    )


def eu_search(query: str, lang: str = "es", rows: int = 12, fq: str = "type:GAME") -> list[Candidate]:
    params = {"q": query, "fq": fq, "wt": "json", "rows": str(rows), "sort": "score desc"}
    url = EU_SEARCH.format(lang=lang) + "?" + urllib.parse.urlencode(params)
    docs = http_json(url).get("response", {}).get("docs", [])
    return [_eu_doc_to_candidate(d) for d in docs]


def nsuid_from_title_id(tid: str, country: str = "ES") -> str | None:
    """ec.nintendo.com/apps/<TID>/<PAÍS> redirige a la ficha de la tienda; la URL lleva el NSUID."""
    final = _final_url(APPS_REDIRECT.format(tid=tid.upper(), country=country.upper()))
    m = re.search(r"(70\d{12})", final)
    return m.group(1) if m else None


def _jstr(s: str) -> str:
    try:
        return json.loads('"' + s + '"')
    except ValueError:
        return s


def nintendo_us_by_title_id(tid: str, country: str = "US") -> list[Candidate]:
    """Tienda de Nintendo de América (nintendo.com/us): ec.nintendo.com/apps/<TID>/US lleva a la ficha, que trae
    el Title ID («applicationId»), el nombre, el editor, el NSUID y las imágenes. Tiene juegos que la europea no."""
    final = _final_url(APPS_REDIRECT.format(tid=tid.upper(), country=country.upper()))
    if "/store/products/" not in final:
        return []
    page = http_get(final, {"Accept": "text/html"}).decode("utf-8", "replace")
    if f'"applicationid":"{tid.lower()}"' not in page.lower():
        return []                                   # no es la ficha de este juego
    m = re.search(r'"@type":\["VideoGame","Product"\],"name":"((?:[^"\\]|\\.)*)"', page)
    title = _jstr(m.group(1)).strip() if m else ""
    if not title:
        m = re.search(r'og:title"[^>]*content="([^"]*)"', page)
        title = re.sub(r"\s+for Nintendo Switch.*$", "", html.unescape(m.group(1))).strip() if m else ""
    if not title:
        return []
    pub = re.search(r'"softwarePublisher":"((?:[^"\\]|\\.)*)"', page)
    nsuid = re.search(r'"nsuid":"(70\d{12})"', page)
    rel = re.search(r'"releaseDate":"(\d{4}-\d{2}-\d{2})', page)
    icon = re.search(r'productImage\(\{\\"shape\\":\\"square\\"\}\)":\{"__typename":"CloudinaryAsset","url":"([^"]+)"', page)
    ban = re.search(r'og:image"[^>]*content="([^"]*)"', page)
    return [Candidate("Nintendo US", title=title, publisher=_jstr(pub.group(1)) if pub else "",
                      release=rel.group(1) if rel else "", nsuid=nsuid.group(1) if nsuid else "",
                      title_id=tid.upper(), icon_url=_jstr(icon.group(1)) if icon else "",
                      banner_url=html.unescape(ban.group(1)) if ban else "", exact=True)]


def nintendo_by_title_id(tid: str, country: str = "ES", lang: str = "es") -> list[Candidate]:
    """Primero la eShop europea; si no tiene el juego (o no da su nombre), la de América."""
    cands: list[Candidate] = []
    err = None
    try:
        nsuid = nsuid_from_title_id(tid, country)
        if nsuid:
            cands = eu_search("*", lang, rows=3, fq=f"nsuid_txt:{nsuid}")
            for c in cands:
                c.exact, c.title_id = True, tid.upper()
            if not cands:  # la ficha existe pero el buscador no la indexa: al menos devolvemos el NSUID
                cands = [Candidate("Nintendo", nsuid=nsuid, title_id=tid.upper(), exact=True)]
    except Exception as e:  # noqa: BLE001
        err = e
    if not any(c.title for c in cands):
        try:
            cands += nintendo_us_by_title_id(tid)
        except Exception as e:  # noqa: BLE001
            err = err or e
    if not cands and err:
        raise err
    return cands


# --- titledb --------------------------------------------------------------------
def titledb_cache_path(cache_dir: str, region: str) -> str:
    return os.path.join(cache_dir, f"titledb_{region}.idx.json")


def titledb_update(cache_dir: str, region: str = "ES.es",
                   progress: Callable | None = None, cancelled: Callable | None = None) -> int:
    """Descarga <region>.json (~90 MB) y guarda un índice compacto TID -> datos."""
    os.makedirs(cache_dir, exist_ok=True)
    url = TITLEDB_RAW.format(region=region)
    with urllib.request.urlopen(_req(url, {"Accept-Encoding": "identity"}), timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        buf = bytearray()
        while True:
            if cancelled and cancelled():
                raise InterruptedError
            c = r.read(1 << 20)
            if not c:
                break
            buf += c
            if progress:
                progress((len(buf), total or len(buf)))
    data = json.loads(buf.decode("utf-8", "replace"))
    idx = {}
    for v in data.values():
        tid = (v.get("id") or "").upper()
        if not tid:
            continue
        idx[tid] = {k: v.get(k) for k in ("name", "publisher", "iconUrl", "bannerUrl",
                                         "releaseDate", "screenshots") if v.get(k)}
        if "screenshots" in idx[tid]:
            idx[tid]["screenshots"] = idx[tid]["screenshots"][:3]
    path = titledb_cache_path(cache_dir, region)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:       # a medias nunca: se cambia al final
        json.dump(idx, fh, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    return len(idx)


def titledb_lookup(cache_dir: str, tid: str, region: str = "ES.es") -> list[Candidate]:
    p = titledb_cache_path(cache_dir, region)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as fh:
        idx = json.load(fh)
    v = idx.get(tid.upper())
    if not v:
        return []
    rd = str(v.get("releaseDate") or "")
    return [Candidate("titledb", title=v.get("name", ""), publisher=v.get("publisher", ""),
                      release=f"{rd[:4]}-{rd[4:6]}-{rd[6:8]}" if len(rd) == 8 else rd,
                      title_id=tid.upper(), icon_url=v.get("iconUrl", ""),
                      banner_url=v.get("bannerUrl", ""), extra_images=v.get("screenshots", []),
                      exact=True)]


# --- SteamGridDB ------------------------------------------------------------------
def sgdb_search(name: str, key: str, limit: int = 3) -> list[Candidate]:
    h = {"Authorization": f"Bearer {key}"}
    res = http_json(f"{SGDB}/search/autocomplete/{urllib.parse.quote(name)}", h).get("data", [])
    out = []
    for g in res[:limit]:
        gid = g.get("id")
        c = Candidate("SteamGridDB", title=g.get("name", ""),
                      release=str(g.get("release_date") or ""))
        try:
            icons = http_json(f"{SGDB}/grids/game/{gid}?dimensions=512x512,1024x1024", h).get("data", [])
            icons += http_json(f"{SGDB}/icons/game/{gid}", h).get("data", [])
            heroes = http_json(f"{SGDB}/heroes/game/{gid}", h).get("data", [])
        except Exception:  # noqa: BLE001
            icons, heroes = [], []
        urls = [i.get("url") for i in icons if i.get("url") and not i["url"].endswith(".ico")]
        c.icon_url = urls[0] if urls else ""
        c.extra_images = urls[1:6]
        c.banner_url = heroes[0]["url"] if heroes else ""
        out.append(c)
    return out


# --- orquestación ---------------------------------------------------------------
def search_all(title_id: str, name: str, *, country: str = "ES", lang: str = "es",
               cache_dir: str = "", sgdb_key: str = "", force_others: bool = False,
               titledb_region: str = "ES.es", progress=None, cancelled=None) -> SearchResult:
    """Nintendo (por TID y luego por nombre); si no hay nada (o force_others), otras fuentes."""
    res = SearchResult()

    def step(i: int):
        if cancelled and cancelled():
            raise InterruptedError
        if progress:
            progress((i, 4))

    step(0)
    if title_id:
        try:
            res.candidates += nintendo_by_title_id(title_id, country, lang)
        except Exception as e:  # noqa: BLE001
            res.notes.append("⚠ " + tr("Nintendo (por Title ID): {error}", error=e))
    step(1)
    if name and not any(c.exact and c.title for c in res.candidates):
        try:
            res.candidates += eu_search(name, lang)
        except Exception as e:  # noqa: BLE001
            res.notes.append("⚠ " + tr("Nintendo (por nombre): {error}", error=e))
    step(2)
    if force_others or not res.candidates:
        if title_id and cache_dir:
            try:
                got = titledb_lookup(cache_dir, title_id, titledb_region)
                if not got and not os.path.exists(titledb_cache_path(cache_dir, titledb_region)):
                    res.notes.append("ℹ " + tr("titledb: aún no descargado (Ajustes → Actualizar titledb)."))
                res.candidates += got
            except Exception as e:  # noqa: BLE001
                res.notes.append(f"⚠ titledb: {e}")
        if sgdb_key and name:
            try:
                res.candidates += sgdb_search(name, sgdb_key)
            except Exception as e:  # noqa: BLE001
                res.notes.append(f"⚠ SteamGridDB: {e}")
        elif name:
            res.notes.append("ℹ " + tr("SteamGridDB: pon tu clave en Ajustes para buscar iconos allí."))
    step(4)
    # sin duplicados (mismo NSUID o mismo título+fuente); exactos primero
    seen, uniq = set(), []
    for c in sorted(res.candidates, key=lambda c: (not c.exact, c.source != "Nintendo")):
        k = (c.source, c.nsuid or c.title.lower())
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    res.candidates = uniq
    return res
