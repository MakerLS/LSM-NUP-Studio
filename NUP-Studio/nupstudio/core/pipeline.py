"""Camino único para publicar, se parta de una carpeta o de un NUP.

    NUP ──(extraer en RAW)──┐
                            ├─► carpeta RAW (base/, updates/, dlc/) + metadatos editados
    carpeta ────────────────┘          │
                                       ├─► NUP con la compresión indicada (RAW por defecto)
                                       └─► TUNEADOS/[TID]/[TID][NUP] y [TID][FILES] (tal cual, sin trocear)

- Partiendo de un NUP, la carpeta RAW es la extraída (junto al NUP), y lleva icon.jpg editado.
- Partiendo de una carpeta, ESA es la carpeta RAW: no se copia ni se modifica; el icono editado
  solo se añade a lo publicado.
- El NUP siempre se genera desde la carpeta RAW, con los metadatos editados.
"""
from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field

from ..i18n import N_, tr
from . import format as F
from .archive import (FILES_TAG, FINAL_DIR, LZ4B_TAG, NLAUNCHER_TAG, NUP_TAG, NUP_ZSTD_TAG, PUBLISH_DIR, RAW_FILES_TAG, precheck,
                      bundle_name, publish_dir, publish_nlauncher, publish_nup, publish_nx2flow,
                      publish_nx2prep, publish_raw_files, PREP_TAG)
from .checkraw import check_raw_folder
from .infofile import content_label, info_header, write_info
from .nx2flow import folder_name_for
from .verifycache import ensure_verified, mark_verified
from .metaedit import AppMeta
from .naming import finalize_name, nup_filename, tag_from_counts
from .policy import ZSTD_LEVELS, DEFAULT_ZSTD, policy_for, zstd_suffix
from .sources import build_inputs, discover
from .writer import WriteResult, phased, write_nup


@dataclass
class Variant:
    key: str                     # "raw" | "spec" | "lz4b"
    tag: str                     # "NUP][RAW" ...
    nups: list[WriteResult] = field(default_factory=list)
    names: list[str] = field(default_factory=list)          # nombres publicados
    published: list[str] = field(default_factory=list)      # rutas dentro de TUNEADOS


@dataclass
class PublishResult:
    variants: list[Variant] = field(default_factory=list)
    local_nups: list[WriteResult] = field(default_factory=list)   # NUP RAW junto al dump (Empaquetar)
    root: str = ""
    # SALIDA: lo que se sube (NUP para N Launcher + carpeta: NX2-Flow o RAW)
    final_root: str = ""
    final_nup: list[str] = field(default_factory=list)
    final_folder: list[str] = field(default_factory=list)
    final_folder_skipped: bool = False
    final_nups: list = field(default_factory=list)       # [(etiqueta, [rutas])] de cada NUP de SALIDA
    final_folders: list = field(default_factory=list)    # [(etiqueta, [rutas])] de cada carpeta de SALIDA
    icon: bytes | None = None                            # el icono que se ve en la consola (Switch 1: con marco)


# TUNEADOS guarda SIEMPRE y SOLO el NUP en RAW (el santo grial). A SALIDA llega el NUP del formato
# elegido en «Compresión» (RAW, o ZSTD MIN/MED/MAX) y una carpeta: para NX2-Flow (check NX2-Flow) o la RAW tal cual.
def nup_tag_for(policy, zstd_level: int = ZSTD_LEVELS[DEFAULT_ZSTD][0]) -> str:
    """RAW -> [TID][NUP][RAW] · Zstd -> [TID][NUP][ZSTD][MIN|MED|MAX] · LZ4B -> [TID][NUP][LZ4B]."""
    key = policy if isinstance(policy, str) else policy.key
    if key == "spec":
        return f"{NUP_ZSTD_TAG}][{zstd_suffix(zstd_level)}"
    return {"lz4b": LZ4B_TAG}.get(key, NUP_TAG)


def chosen_key(zstd: bool = False, lz4b: bool = False) -> str:
    """El formato que va a SALIDA."""
    return "spec" if zstd else ("lz4b" if lz4b else "raw")


NO_BASE_MSG = N_("No lleva el juego base: no se prepara ni se publica. Las partes sueltas (solo update / "
                  "solo DLC) no se usan por separado: júntalas con la base en un dump (base/, "
                  "updates/<versión>/, dlc/<id>/) y empaquétalo.")


def has_base(kinds) -> bool:
    """Solo se prepara lo que lleva el juego base: [GAME], [GAME + UPDATE], [GAME + DLC], [GAME + UPDATE + DLC]."""
    return any(int(k) == int(F.Kind.BASE) for k in kinds)


def variant_keys(zstd: bool = False, lz4b: bool = False, want_nup: bool = True) -> list[str]:
    """NUPs que se crean: siempre RAW (para TUNEADOS) y, si a SALIDA va otro formato, también ese."""
    k = chosen_key(zstd, lz4b)
    return ["raw"] + ([k] if k != "raw" and want_nup else [])


# «TODAS»: todos los NUP (RAW, ZSTD MIN/MED/MAX, LZ4B) y todas las carpetas (NX2-Flow, RAW)
ALL_FORMATS = [("raw", 0)] + [("spec", lvl) for lvl, _l in ZSTD_LEVELS.values()] + [("lz4b", 0)]
NLAUNCHER = "nlauncher"
NX2PREP = "nx2prep"                              # NX2-Flow «preparado»: el NUP + su código y romfs.map
ALL_FOLDERS = [True, NLAUNCHER, False]           # carpetas: True NX2-Flow, «nlauncher» N Launcher, False RAW


def folder_tag(kind) -> str:
    if kind == NX2PREP:
        return PREP_TAG
    return NLAUNCHER_TAG if kind == NLAUNCHER else FILES_TAG if kind else RAW_FILES_TAG


def folder_label(kind) -> str:
    if kind == NX2PREP:
        return "LZ4B NX2-Flow"
    return "N Launcher" if kind == NLAUNCHER else "NX2-Flow" if kind else "RAW"


def formats_from(zstd: bool = False, lz4b: bool = False, zstd_level: int = ZSTD_LEVELS[DEFAULT_ZSTD][0]) -> list:
    """[(clave, nivel)] de una sola elección (la de siempre)."""
    key = chosen_key(zstd, lz4b)
    return [(key, zstd_level if key == "spec" else 0)]


def format_tag(fmt: tuple) -> str:
    return nup_tag_for(fmt[0], fmt[1] or ZSTD_LEVELS[DEFAULT_ZSTD][0])


def format_label(fmt: tuple) -> str:
    """RAW · ZSTD MED · LZ4B…"""
    return format_tag(fmt).replace("NUP][", "").replace("][", " ")


def precheck_publish(site: str, title_id: str, zstd: bool = False, lz4b: bool = False,
                     zstd_level: int = ZSTD_LEVELS[DEFAULT_ZSTD][0]) -> None:
    """Antes de trabajar: ni el NUP RAW de TUNEADOS ni el NUP elegido de SALIDA deben existir ya."""
    precheck(site, title_id, NUP_TAG)                                       # TUNEADOS/[TID]/[TID][NUP][RAW]
    precheck(site, title_id, nup_tag_for(chosen_key(zstd, lz4b), zstd_level), FINAL_DIR)


def title_dirs(site: str, title_id: str) -> list[str]:
    """Carpetas [TID] de ese juego que existen ya en TUNEADOS y SALIDA."""
    return [d for d in (os.path.join(site, area, bundle_name(title_id)) for area in (PUBLISH_DIR, FINAL_DIR))
            if os.path.isdir(d)]


def clear_title(site: str, title_id: str) -> list[str]:
    """Borra TUNEADOS/[TID] y SALIDA/[TID] enteras (para rehacerlo todo limpio). Devuelve lo borrado."""
    gone = title_dirs(site, title_id)
    for d in gone:
        shutil.rmtree(d)
    return gone


def wipe_previous(site: str, title_id: str, paths: list[str] = (), progress=None) -> bool:
    """Siempre limpio: borra lo de antes de ese Title ID (TUNEADOS/SALIDA) y las rutas dadas (la carpeta RAW o el
    NUP junto al origen). Si hay algo que borrar, la barra lo dice: «Preparando carpeta». Devuelve si borró algo."""
    from .parts import find_parts
    old = title_dirs(site, title_id) + [p for p in paths if os.path.exists(p)]
    if not old:
        return False
    if progress:
        progress((0, 1, "", tr("Preparando carpeta")))
    clear_title(site, title_id)
    for p in paths:
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.exists(p):
            for part in find_parts(p):
                os.remove(part)
    if progress:
        progress((1, 1, "", tr("Preparando carpeta")))
    return True


def files_already_published(site: str, title_id: str, area: str = FINAL_DIR, tag: str = FILES_TAG) -> bool:
    d = publish_dir(site, title_id, tag, area)
    return os.path.isdir(d) and bool(os.listdir(d))


def app_to_meta(app: AppMeta) -> F.Meta:
    return F.Meta(title=app.title or None, publisher=app.publisher or None,
                  display_version=app.display_version or None, icon=app.icon,
                  nacp=app.nacp, titles=dict(app.titles or {}), build_id=app.build_id)


def build_from_folder(folder: str, app: AppMeta, title_id_override: int | None = None):
    pkgs = discover(folder)
    if not pkgs:
        raise ValueError(tr("No hay base/, updates/ ni dlc/ en {folder}", folder=folder))
    if title_id_override:
        for p in pkgs:
            if p.kind in (F.Kind.BASE, F.Kind.UPDATE):
                p.title_id = title_id_override
    return pkgs, build_inputs(pkgs, app_to_meta(app), source_label=os.path.basename(os.path.normpath(folder)))


def _groups(out: str, inputs, split_mode: str):
    if split_mode != "per_package":
        return [(out, inputs)]
    stem = out[:-4] if out.lower().endswith(".nup") else out
    groups = []
    base = [p for p in inputs if p.kind == F.Kind.BASE]
    if base:
        groups.append((out, base))
    for p in inputs:
        if p.kind == F.Kind.UPDATE:
            groups.append((f"{stem}.update.{p.version}.nup", [p]))
    dlc = [p for p in inputs if p.kind == F.Kind.ADDON]
    if dlc:
        groups.append((f"{stem}.dlc.nup", dlc))
    return groups


def publish_from_raw_folder(raw_folder: str, app: AppMeta, title_id: str, site: str, *,
                            zstd: bool = False, zstd_level: int = ZSTD_LEVELS[DEFAULT_ZSTD][0],
                            lz4b: bool = False, local_nup: str | None = None, split_mode: str = "single",
                            title_id_override: int | None = None, progress: Callable | None = None,
                            cancelled: Callable | None = None, cache_dir: str | None = None,
                            fat32: bool = False, clean: bool = False, nx2flow: bool = True,
                            want_nup: bool = True, want_folder: bool = True, formats: list | None = None,
                            folders: list | None = None) -> PublishResult:
    """Desde la carpeta RAW:
       TUNEADOS/[TID]/[TID][NUP][RAW]/…[RAW].nup + info.txt + icon.jpg       (siempre, solo eso)
       SALIDA/[TID]/[TID][NUP][RAW | ZSTD][MIN|MED|MAX]/…nup                  (el formato elegido)
       SALIDA/[TID]/[TID][FILES][NX2-FLOW]/<Nombre>/  carpeta para NX2-Flow           (nx2flow=True)
       SALIDA/[TID]/[TID][FILES][RAW]/<Nombre>/       la carpeta RAW tal cual          (nx2flow=False)
       SALIDA/[TID]/info.txt + icon.jpg
    want_nup / want_folder: sin marcar, ese NUP / esa carpeta no van a SALIDA (TUNEADOS no cambia).
    formats / folders: varios a la vez («TODAS»): [(clave, nivel zstd)] y [nx2flow…]. Si no se dan, salen de
    zstd/lz4b/zstd_level y de nx2flow (una sola elección).
    local_nup: además deja el NUP RAW ahí (Empaquetar, junto al dump). Todo NUP creado se verifica.
    fat32: lo de SALIDA, preparado para una tarjeta FAT32 (lo que pase de 4 GiB, en partes).
    clean: antes de empezar se borra todo lo que hubiera de ese Title ID en TUNEADOS y SALIDA (siempre limpio)."""
    res = PublishResult()
    original_icon = app.icon
    app = console_icon(app, raw_folder, title_id)
    res.icon = app.icon
    pkgs, inputs = build_from_folder(raw_folder, app, title_id_override)
    if not has_base(p.kind for p in pkgs):
        raise ValueError(tr(NO_BASE_MSG))
    errors, _warns = check_raw_folder(raw_folder, pkgs)      # ¿de verdad es una carpeta RAW?
    if errors:
        raise ValueError(tr("La carpeta no es un dump RAW utilizable:") + "\n- " + "\n- ".join(errors))
    formats = (formats if formats is not None else formats_from(zstd, lz4b, zstd_level)) if want_nup else []
    # el NUP LZ4B preparado para NX2-Flow va con los NUP (no con las carpetas): con él, también el NUP LZ4B
    prep = want_nup and folders is not None and NX2PREP in folders
    folders = [f for f in (folders if folders is not None else [nx2flow]) if f != NX2PREP] if want_folder else []
    if prep:
        if ("lz4b", 0) not in formats:
            formats = list(formats) + [("lz4b", 0)]
        folders.append(NX2PREP)
    args = (res, pkgs, inputs, app, title_id, site, formats, folders, local_nup, split_mode, progress, cancelled,
            cache_dir, fat32, raw_folder, original_icon)
    if clean:
        clear_title(site, title_id)
        try:
            return _publish_raw_folder(*args)
        except BaseException:
            clear_title(site, title_id)        # cancelado o fallido: no queda nada (ni lo viejo ni lo nuevo)
            raise
    return _publish_raw_folder(*args)


def console_icon(app: AppMeta, raw_folder: str, title_id: str) -> AppMeta:
    """Juego de Switch 1: el icono, con el marco encima (es lo que se verá en N Launcher, NX2-Flow…)."""
    if not app.icon:
        return app
    from dataclasses import replace
    from .icons import frame_switch1
    from .nx2flow import console_name, pkgs_kind
    try:
        tid = int(title_id, 16)
    except (TypeError, ValueError):
        tid = 0
    try:
        kind = pkgs_kind(discover(raw_folder), tid)
    except Exception:  # noqa: BLE001
        kind = None
    if console_name(kind) != "Switch 1":
        return app
    return replace(app, icon=frame_switch1(app.icon))


def _publish_raw_folder(res, pkgs, inputs, app, title_id, site, formats, folders, local_nup, split_mode,
                        progress, cancelled, cache_dir, fat32, raw_folder, original_icon=None) -> PublishResult:
    precheck(site, title_id, NUP_TAG)                                       # TUNEADOS/[TID]/[TID][NUP][RAW]
    for fmt in formats:
        precheck(site, title_id, format_tag(fmt), FINAL_DIR)
    tmp_root = os.path.join(site, PUBLISH_DIR, bundle_name(title_id), ".temp_nup")
    shutil.rmtree(tmp_root, ignore_errors=True)
    # siempre el RAW (TUNEADOS) y, además, cada formato de SALIDA que no sea RAW
    todo = [("raw", 0)] + [f for f in formats if f[0] != "raw"]
    to_final = {format_tag(f) for f in formats}
    try:
        for key, lvl in todo:
            level = lvl or ZSTD_LEVELS[DEFAULT_ZSTD][0]
            v = Variant(key, nup_tag_for(key, level))
            tmpd = os.path.join(tmp_root, v.tag.replace("][", "_"))
            os.makedirs(tmpd)
            local = local_nup if (key == "raw" and local_nup) else None
            out = local or os.path.join(tmpd, "publicar.nup")
            label = format_label((key, level))
            for path, pk in _groups(out, inputs, split_mode):
                r = write_nup(path, pk, policy_for(key, level), cancelled=cancelled,
                              progress=phased(progress, tr("Creando NUP [{tag}]", tag=label)))
                if local:
                    finalize_name(r)            # [RAW] según el contenido real
                # lo que creamos también se verifica entero antes de copiarlo a ningún sitio
                ensure_verified(r.path, cache_dir if local else None, progress, cancelled,
                                phase=tr("Verificando NUP [{tag}]", tag=label))
                v.nups.append(r)
            counts = {c: sum(r.counts.get(c, 0) for r in v.nups) for c in (0, 1, 2)}
            name = nup_filename(app.title or "juego", app.display_version or "", tag_from_counts(counts))
            if local:
                v.names = [os.path.basename(r.path) for r in v.nups]
                res.local_nups = v.nups
            else:                                # mismos sufijos que los locales en modo «por paquete»
                stem = name[:-4]
                v.names = [stem + os.path.basename(r.path)[len("publicar"):] for r in v.nups]
            if key == "raw":                     # el santo grial: TUNEADOS
                v.published = publish_nup([r.path for r in v.nups], title_id, site,
                                          phased(progress, tr("Copiando NUP [{tag}] a {folder}", tag="RAW", folder=PUBLISH_DIR)),
                                          cancelled, names=v.names, tag=NUP_TAG)
                for r, dst in zip(v.nups, v.published):  # mismo archivo (enlace) = ya verificado
                    if os.path.samefile(r.path, dst):
                        mark_verified(cache_dir, dst)
            if v.tag in to_final:                # elegido: SALIDA
                srcs = v.published if key == "raw" else [r.path for r in v.nups]
                dsts = publish_nup(srcs, title_id, site,
                                   phased(progress, tr("Copiando NUP [{tag}] a {folder}", tag=label, folder=FINAL_DIR)),
                                   cancelled, names=v.names, tag=v.tag, area=FINAL_DIR, fat32=fat32)
                res.final_nup += dsts
                res.final_nups.append((v.tag, dsts))
                for src, dst in zip(srcs, dsts):
                    if os.path.isfile(dst) and os.path.samefile(src, dst):
                        mark_verified(cache_dir, dst)
            shutil.rmtree(tmpd, ignore_errors=True)   # libera el espacio de este NUP temporal ya
            res.variants.append(v)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    res.root = os.path.dirname(publish_dir(site, title_id, NUP_TAG))
    # TUNEADOS/[TID]/info.txt + icon.jpg: lo necesario para publicar después sin reprocesar
    base = next((p for p in pkgs if p.kind == F.Kind.BASE), None)
    header = info_header(title_id, pkgs, app, app.build_id or (base.build_id if base else None),
                         sum(p.size for p in pkgs))
    # (aquí, el icono del juego tal cual: el marco es solo para lo que se ve en la consola)
    write_info(res.root, title_id, header, icon=original_icon if original_icon is not None else app.icon)

    # SALIDA/[TID]/[TID][FILES][NX2-FLOW]: carpeta para NX2-Flow (exefs + romfs.bin con la base y las updates,
    # y cada DLC en aoc/<id>/romfs.bin) · o SALIDA/[TID]/[TID][FILES][RAW]: la carpeta RAW tal cual
    gname = folder_name_for(app.title or "", title_id)
    for nx2flow in folders:
        if files_already_published(site, title_id, tag=folder_tag(nx2flow)):
            res.final_folder_skipped = True
            continue
        if nx2flow == NX2PREP:
            # el NUP que va dentro, sin escribir otro: el LZ4B si se ha hecho (ocupa menos en la SD), si no el RAW de
            # TUNEADOS (el que se hace siempre). Los dos se leen del NUP donde están; Zstandard no se usa aquí.
            lz4 = next((d for tag, d in res.final_nups if tag == LZ4B_TAG), None)
            srcs = lz4 or next(x for x in res.variants if x.key == "raw").published
            from .parts import find_parts
            dsts = publish_nx2prep(
                [find_parts(p) for p in srcs], title_id, site, gname, app.title or "", app.publisher or "",
                app.display_version or "", app.icon, app.nacp,
                phased(progress, tr("Creando carpeta NX2-Flow (NUP)")), cancelled, fat32=fat32)
        elif nx2flow == NLAUNCHER:
            dsts = publish_nlauncher(
                pkgs, title_id, site, app.title or "", app.publisher or "", app.display_version or "", app.icon,
                app.nacp, phased(progress, tr("Creando carpeta N Launcher (romfs.bin)")), cancelled, fat32=fat32)
        elif nx2flow:
            dsts = publish_nx2flow(
                pkgs, title_id, site, gname, app.title or "",
                app.publisher or "", app.display_version or "", app.icon, app.nacp,
                phased(progress, tr("Creando carpeta NX2-Flow (romfs.bin)")), cancelled, fat32=fat32)
        else:
            dsts = publish_raw_files(raw_folder, title_id, site, gname, progress, cancelled, fat32=fat32)
        res.final_folder += dsts
        res.final_folders.append((folder_tag(nx2flow), dsts))
    res.final_root = os.path.dirname(publish_dir(site, title_id, NUP_TAG, FINAL_DIR))
    fh = dict(header)
    fh.pop("CONTENIDO", None)
    out = {"TITLE_ID": fh.pop("TITLE_ID"), "NOMBRE": fh.pop("NOMBRE")}
    if formats:
        out["CONTENIDO_NUP"] = (content_label(pkgs) + "   (N Launcher · "
                                + ", ".join(format_label(f) for f in formats)
                                + (", LZ4B NX2-Flow" if NX2PREP in folders else "") + ")")
    dirs = [f for f in folders if f != NX2PREP]
    if dirs:
        out["CONTENIDO_CARPETA"] = "  ·  ".join(
            content_label(pkgs) + f"   ({folder_label(nx2)})" for nx2 in dirs)
    out["TARJETA_SD"] = "FAT32 (> 4 GiB en partes 00, 01…)" if fat32 else "exFAT"
    fh = {**out, **fh}
    os.makedirs(res.final_root, exist_ok=True)
    write_info(res.final_root, title_id, fh, icon=original_icon if original_icon is not None else app.icon)
    return res
