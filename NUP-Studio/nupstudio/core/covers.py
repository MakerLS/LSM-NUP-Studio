"""Carátulas para NX2-Flow, compuestas aquí con el icono en grande, el nombre del juego y el editor del NUP:

    nx2-flow/covers/<TitleID>.jpg        la portada
    nx2-flow/covers/full/<TitleID>.jpg   la caja entera (trasera, lomo y portada)

Van dentro de cada carpeta de SALIDA para la consola, así llegan a la SD con el juego. No se toca
covers/ids.txt (es uno solo en la SD).

Icono y banner: el del propio juego si lo trae; si no, el de la eShop (por Title ID). El banner puesto a mano
se guarda en CARATULAS\\banner\\<TID>.jpg junto al programa."""
from __future__ import annotations

import io
import os

from .archive import FINAL_DIR, NLAUNCHER_TAG, RAW_FILES_TAG
from .metasearch import http_get


def console_dirs(pr) -> list[str]:
    """Las carpetas «NX2-Flow» de SALIDA (NUP y carpeta NX2-Flow). Ni la RAW ni la de N Launcher: N Launcher no usa
    carátulas, solo el icono (game/icon.jpg)."""
    out = []
    for tag, paths in list(pr.final_nups) + list(pr.final_folders):
        if tag in (RAW_FILES_TAG, NLAUNCHER_TAG) or not paths:
            continue
        d = os.path.dirname(os.path.dirname(paths[0]))           # …/nx2-flow/games/<juego> -> …/nx2-flow
        if os.path.basename(d) == "nx2-flow" and d not in out:
            out.append(d)
    return out


def write_to(dirs: list[str], tid: str, front: bytes | None, full: bytes | None) -> None:
    for d in dirs:
        for data, sub in ((front, "covers"), (full, os.path.join("covers", "full"))):
            if data:
                os.makedirs(os.path.join(d, sub), exist_ok=True)
                with open(os.path.join(d, sub, f"{tid.upper()}.jpg"), "wb") as fh:
                    fh.write(data)


def add_to_salida(pr, tid: str, icon: bytes | None, title: str, publisher: str) -> bool:
    """Pone la portada y la caja compuestas en cada carpeta de la consola de SALIDA. True si se han puesto."""
    dirs = console_dirs(pr)
    if not dirs or not (icon or title):
        return False
    front, full = compose(icon, title or tid, publisher)
    write_to(dirs, tid, front, full)
    return True


def salida_dirs(site: str, tid: str) -> list[str]:
    """Las carpetas «NX2-Flow» de la consola que ya haya en SALIDA/[TID] (para cambiar la carátula sin rehacer)."""
    root = os.path.join(site, FINAL_DIR, f"[{tid.upper()}]")
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for n in names:
        d = os.path.join(root, n, "nx2-flow")
        if RAW_FILES_TAG not in n and os.path.isdir(d):
            out.append(d)
    return out


# ------------------------------------------------------------------ banner puesto a mano (CARATULAS junto al programa)
MANUAL_DIR = "CARATULAS"
FRONT_SIZE = (394, 640)            # portada: lo que usa NX2-Flow
FULL_SIZE = (830, 640)             # caja abierta: trasera + lomo + portada
BANNER_SIZE = (1600, 900)          # 16:9, la medida de la imagen que se publica


def manual_path(site: str, tid: str, kind: str = "banner") -> str:
    sub = {"banner": "banner"}[kind]
    return os.path.join(site, MANUAL_DIR, sub, f"{tid.upper()}.jpg")


def _readf(p: str) -> bytes | None:
    try:
        with open(p, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def save_manual(site: str, tid: str, kind: str, data: bytes | None) -> bytes | None:
    """Guarda (ajustada a su tamaño) una imagen elegida a mano; data=None la quita. Devuelve lo guardado."""
    p = manual_path(site, tid, kind)
    if data is None:
        try:
            os.remove(p)
        except OSError:
            pass
        return None
    size = {"banner": BANNER_SIZE}[kind]
    out = fit(data, size, tolerance=0.2)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "wb") as fh:
        fh.write(out)
    os.replace(p + ".tmp", p)
    return out


def eshop_banner(tid: str, cache_dir: str, get=http_get) -> bytes | None:
    """El banner apaisado de la eShop (europea y, si no, la de América), guardado en la caché."""
    p = os.path.join(cache_dir, "covers", f"{tid.upper()}_banner.jpg")
    data = _readf(p)
    if data:
        return data
    from .metasearch import nintendo_by_title_id
    try:
        urls = [c.banner_url for c in nintendo_by_title_id(tid, "ES", "es") if c.banner_url]
    except Exception:  # noqa: BLE001
        return None
    for u in urls:
        try:
            data = get(u)
        except Exception:  # noqa: BLE001
            continue
        if _is_image(data) and _wide(data):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(data)
            return data
    return None


def eshop_icon(tid: str, cache_dir: str | None, get=http_get) -> bytes | None:
    """El icono de la eShop (cuadrado, ya normalizado), para cuando el juego no trae el suyo. Se guarda en la caché."""
    p = os.path.join(cache_dir, "covers", f"{tid.upper()}_icon.jpg") if cache_dir else ""
    data = _readf(p) if p else None
    if data:
        return data
    from .icons import normalize_icon
    from .metasearch import nintendo_by_title_id
    try:
        urls = [c.icon_url for c in nintendo_by_title_id(tid, "ES", "es") if c.icon_url]
    except Exception:  # noqa: BLE001
        return None
    for u in urls:
        try:
            data = normalize_icon(get(u))
        except Exception:  # noqa: BLE001
            continue
        if p:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(data)
        return data
    return None


def banner_for(tid: str, cache_dir: str | None, site: str | None = None, get=http_get) -> bytes | None:
    """El puesto a mano si lo hay; si no, el de la eShop."""
    if site:
        data = _readf(manual_path(site, tid, "banner"))
        if data:
            return data
    return eshop_banner(tid, cache_dir, get) if cache_dir else None


def has_banner(tid: str, cache_dir: str | None, site: str | None) -> bool:
    """¿Ese juego tiene banner? El puesto a mano o el de la eShop ya bajado (sin ir a internet)."""
    tid = (tid or "").upper()
    if len(tid) != 16:
        return False
    if site and os.path.isfile(manual_path(site, tid, "banner")):
        return True
    return bool(cache_dir) and os.path.isfile(os.path.join(cache_dir, "covers", f"{tid}_banner.jpg"))


def _is_image(data: bytes | None) -> bool:
    return bool(data) and (data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
                           or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))


def _wide(data: bytes) -> bool:
    w, h = _open(data).size
    return h > 0 and w / h >= 1.4


# ------------------------------------------------------------------ imágenes
def _open(data: bytes):
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    im.load()
    return im.convert("RGB")


def _jpeg(im) -> bytes:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=92)
    return buf.getvalue()


def _cover_crop(im, size):
    from PIL import Image
    w, h = size
    s = max(w / im.width, h / im.height)
    r = im.resize((max(w, round(im.width * s)), max(h, round(im.height * s))), Image.LANCZOS)
    x, y = (r.width - w) // 2, (r.height - h) // 2
    return r.crop((x, y, x + w, y + h))


def _blurred(im, size, dark: float = 0.55):
    from PIL import ImageEnhance, ImageFilter
    small = _cover_crop(im, (max(1, size[0] // 4), max(1, size[1] // 4)))
    small = small.filter(ImageFilter.GaussianBlur(6))
    return ImageEnhance.Brightness(small.resize(size)).enhance(dark)


def fit(data: bytes, size: tuple[int, int], tolerance: float = 0.12) -> bytes:
    """Una imagen cualquiera al tamaño pedido: si la forma se parece (±12 %, o lo que se diga), se recorta lo que sobre;
    si no, entera y centrada sobre un fondo hecho con ella misma, difuminado."""
    from PIL import Image
    im = _open(data)
    w, h = size
    if abs((im.width / im.height) / (w / h) - 1) <= tolerance:
        return _jpeg(_cover_crop(im, size))
    bg = _blurred(im, size)
    s = min(w / im.width, h / im.height)
    r = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    bg.paste(r, ((w - r.width) // 2, (h - r.height) // 2))
    return _jpeg(bg)


FONTS = ("segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf")
FONT_DIRS = (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), "/usr/share/fonts/truetype/dejavu",
             "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/TTF", "/System/Library/Fonts/Supplemental")


def _font(size: int):
    from PIL import ImageFont
    for d in FONT_DIRS:
        for f in FONTS:
            p = os.path.join(d, f)
            if os.path.isfile(p):
                try:
                    return ImageFont.truetype(p, size)
                except OSError:
                    pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _wrap(draw, text: str, width: int, max_lines: int, start: int, smallest: int):
    """(fuente, líneas): la letra más grande con la que el texto cabe en ese ancho y ese número de líneas."""
    size = start
    while True:
        font = _font(size)
        lines, cur = [], ""
        for word in text.split():
            t = (cur + " " + word).strip()
            if draw.textlength(t, font=font) <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        fits = len(lines) <= max_lines and all(draw.textlength(x, font=font) <= width for x in lines)
        if fits or size <= smallest:
            if not fits:
                lines = lines[:max_lines]
                while lines and draw.textlength(lines[-1] + "…", font=font) > width and len(lines[-1]) > 1:
                    lines[-1] = lines[-1][:-1]
                lines[-1] = lines[-1].rstrip() + "…"
            return font, lines
        size -= 2


def _rounded(im, radius: int):
    from PIL import Image, ImageDraw
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius, fill=255)
    return mask


def _accent(im) -> tuple[int, int, int]:
    """Color principal (el más saturado de los frecuentes) para la raya de abajo."""
    small = im.resize((24, 24)).convert("RGB")
    best, score = (198, 11, 30), -1.0
    for _n, (r, g, b) in sorted(small.getcolors(24 * 24), reverse=True)[:40]:
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / mx if mx else 0
        s = sat * (mx / 255)
        if s > score:
            best, score = (r, g, b), s
    return best


def _front(icon_im, art_im, title: str, publisher: str):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = FRONT_SIZE
    base = art_im or icon_im
    canvas = _blurred(base, FRONT_SIZE, 0.45) if base else Image.new("RGB", FRONT_SIZE, (24, 24, 28))
    if art_im:                                   # banner nítido arriba, a todo el ancho
        band = _cover_crop(art_im, (w, w // 2))
        mask = Image.new("L", band.size, 255)
        grad = Image.linear_gradient("L").resize((w, 50)).point(lambda v: 255 - v)   # se funde con el fondo
        mask.paste(grad, (0, band.height - 50))
        canvas.paste(band, (0, 0), mask)
    isz, iy = (200, w // 2 + 14) if art_im else (300, 64)
    if icon_im:
        ic = icon_im.resize((isz, isz), Image.LANCZOS)
        ix = (w - isz) // 2
        sh = Image.new("L", (isz + 40, isz + 40), 0)
        ImageDraw.Draw(sh).rounded_rectangle((20, 20, isz + 19, isz + 19), 26, fill=170)
        sh = sh.filter(ImageFilter.GaussianBlur(10))
        canvas.paste(Image.new("RGB", sh.size, (0, 0, 0)), (ix - 20, iy - 12), sh)
        ImageDraw.Draw(canvas).rounded_rectangle((ix - 4, iy - 4, ix + isz + 3, iy + isz + 3), 28, fill=(245, 245, 245))
        canvas.paste(ic, (ix, iy), _rounded(ic, 24))
        ty = iy + isz + 26
    else:
        ty = 120
    d = ImageDraw.Draw(canvas)
    pub_h = 34 if publisher else 0
    font, lines = _wrap(d, title, w - 40, 3 if ty < 420 else 2, 40, 18)
    lh = round(font.size * 1.18)
    room = h - 18 - pub_h - ty
    y = ty + max(0, (room - lh * len(lines)) // 2)
    for ln in lines:
        tw = d.textlength(ln, font=font)
        d.text(((w - tw) / 2 + 2, y + 2), ln, font=font, fill=(0, 0, 0))
        d.text(((w - tw) / 2, y), ln, font=font, fill=(255, 255, 255))
        y += lh
    if publisher:
        pf, pl = _wrap(d, publisher, w - 40, 1, 18, 12)
        tw = d.textlength(pl[0], font=pf)
        d.text(((w - tw) / 2, h - 18 - pub_h + 6), pl[0], font=pf, fill=(205, 205, 205))
    d.rectangle((0, h - 8, w, h), fill=_accent(icon_im or base) if (icon_im or base) else (198, 11, 30))
    return canvas


def compose(icon: bytes | None, title: str, publisher: str = "", art: bytes | None = None) -> tuple[bytes, bytes]:
    """(portada, caja abierta): el icono en grande, el nombre del juego y su editor.
    art (banner) solo si se pide expresamente; por defecto no se usa."""
    from PIL import Image, ImageDraw
    icon_im = _open(icon) if _is_image(icon) else None
    art_im = _open(art) if _is_image(art) else None
    front = _front(icon_im, art_im, title, publisher)
    w, h = FULL_SIZE
    fw = FRONT_SIZE[0]
    spine = w - 2 * fw
    full = Image.new("RGB", FULL_SIZE, (20, 20, 24))
    base = art_im or icon_im
    back = _blurred(base, (fw, h), 0.5) if base else Image.new("RGB", (fw, h), (30, 30, 34))
    if art_im:
        shot = _cover_crop(art_im, (fw - 40, (fw - 40) // 2))
        back.paste(shot, (20, 70))
    elif icon_im:
        ic = icon_im.resize((200, 200), Image.LANCZOS)
        back.paste(ic, ((fw - 200) // 2, 90), _rounded(ic, 20))
    bd = ImageDraw.Draw(back)
    font, lines = _wrap(bd, title, fw - 40, 3, 26, 14)
    y = 70 + (fw - 40) // 2 + 30 if art_im else 320
    for ln in lines:
        bd.text((20, y), ln, font=font, fill=(240, 240, 240))
        y += round(font.size * 1.2)
    full.paste(back, (0, 0))
    col = _accent(icon_im or base) if (icon_im or base) else (198, 11, 30)
    sp = Image.new("RGB", (h, spine), col)
    ink = (20, 20, 20) if 0.299 * col[0] + 0.587 * col[1] + 0.114 * col[2] > 150 else (255, 255, 255)
    sd = ImageDraw.Draw(sp)
    sfont, sl = _wrap(sd, title, h - 120, 1, 22, 11)
    sd.text((h - 30 - sd.textlength(sl[0], font=sfont), (spine - sfont.size) // 2 - 2), sl[0], font=sfont,
            fill=ink)
    if icon_im:
        ic = icon_im.resize((spine - 8, spine - 8), Image.LANCZOS)
        sp.paste(ic, (20, 4))
    full.paste(sp.rotate(90, expand=True), (fw, 0))
    full.paste(front, (fw + spine, 0))
    return _jpeg(front), _jpeg(full)
