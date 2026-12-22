"""Camino común: carpeta RAW -> NUP (RAW/Zstd/LZ4B) -> TUNEADOS; comprobación de carpeta RAW."""
import os

import pytest

from nupstudio.core.checkraw import check_raw_folder
from nupstudio.core.metaedit import AppMeta
from nupstudio.core.pipeline import publish_from_raw_folder

from test_core import TID, _write, make_dump

TIDS = f"{TID:016X}"


def test_check_raw_ok_and_bad(tmp_path):
    d = make_dump(tmp_path)
    errs, _w = check_raw_folder(d)
    assert errs == []
    _write(os.path.join(d, "base", "juego.7z.001"), b"x")         # contenedor fuera de romfs
    _write(os.path.join(d, "base", "romfs", "datos.zip"), b"x")   # del juego: se ignora
    errs, _w = check_raw_folder(d)
    assert len(errs) == 1 and "juego.7z.001" in errs[0] and "datos.zip" not in errs[0]
    os.remove(os.path.join(d, "base", "exefs", "main"))
    assert any("exefs/main" in e for e in check_raw_folder(d)[0])
    empty = tmp_path / "vacia"
    empty.mkdir()
    assert check_raw_folder(str(empty))[0]


def test_preparados_raw_only_publicar_chosen(tmp_path):
    """TUNEADOS: SOLO el NUP RAW (+ info/icono). SALIDA: el NUP elegido + carpeta nx2-flow."""
    d = make_dump(tmp_path)
    site = str(tmp_path / "app")
    app = AppMeta(title="J", publisher="LSM-2026", display_version="v65536 + DLCs")
    r = publish_from_raw_folder(d, app, TIDS, site)                               # RAW
    prep = os.path.join(site, "TUNEADOS", f"[{TIDS}]")
    pub = os.path.join(site, "SALIDA", f"[{TIDS}]")
    assert sorted(os.listdir(prep)) == [f"[{TIDS}][NUP][RAW]", "info.txt"]
    assert os.listdir(os.path.join(prep, f"[{TIDS}][NUP][RAW]")) == ["J [v65536 + DLCs] [RAW].nup"]
    assert sorted(os.listdir(pub)) == [f"[{TIDS}][FILES][NX2-FLOW]", f"[{TIDS}][NUP][RAW]", "info.txt"]
    assert os.path.samefile(r.final_nup[0], r.variants[0].published[0])          # RAW: el mismo archivo
    assert not os.path.exists(os.path.join(prep, ".temp_nup"))
    with pytest.raises(FileExistsError):                      # repetir -> no pisa nada
        publish_from_raw_folder(d, app, TIDS, site)
    # ZSTD MAX elegido (otro sitio): TUNEADOS sigue con SOLO el RAW; a SALIDA va el ZSTD
    site2 = str(tmp_path / "app2")
    r2 = publish_from_raw_folder(d, app, TIDS, site2, zstd=True, zstd_level=19,
                                 local_nup=str(tmp_path / "J [v65536 + DLCs] [RAW].nup"))
    prep2 = os.path.join(site2, "TUNEADOS", f"[{TIDS}]")
    pub2 = os.path.join(site2, "SALIDA", f"[{TIDS}]")
    assert sorted(os.listdir(prep2)) == [f"[{TIDS}][NUP][RAW]", "info.txt"]
    assert sorted(os.listdir(pub2)) == [f"[{TIDS}][FILES][NX2-FLOW]", f"[{TIDS}][NUP][ZSTD][MAX]", "info.txt"]
    assert [v.names[0] for v in r2.variants] == ["J [v65536 + DLCs] [RAW].nup", "J [v65536 + DLCs] [ZSTD].nup"]
    assert os.path.exists(tmp_path / "J [v65536 + DLCs] [RAW].nup")       # NUP RAW local (Empaquetar)
    zst = os.path.join(pub2, f"[{TIDS}][NUP][ZSTD][MAX]", "nx2-flow", "games", "J [v65536 + DLCs] [ZSTD].nup")
    assert r2.final_nup == [zst]
    from nupstudio.core.reader import NupReader
    with NupReader(zst) as rd:
        assert rd.stats()["by_codec"][1][0] > 0                          # de verdad lleva Zstd


def test_refuses_non_raw(tmp_path):
    d = make_dump(tmp_path)
    _write(os.path.join(d, "juego.nup"), b"NUP\x01")
    with pytest.raises(ValueError):
        publish_from_raw_folder(d, AppMeta(title="J"), TIDS, str(tmp_path / "a"))


def test_progress_phases(tmp_path):
    """El bloque de progreso indica la fase de cada paso."""
    d = make_dump(tmp_path)
    seen = []

    def prog(p):
        assert isinstance(p, tuple) and len(p) == 4
        if not seen or seen[-1] != p[3]:
            seen.append(p[3])
    publish_from_raw_folder(d, AppMeta(title="J"), TIDS, str(tmp_path / "a"), zstd=True, progress=prog)
    assert seen == ["Creando NUP [RAW]", "Verificando NUP [RAW]", "Copiando NUP [RAW] a TUNEADOS",
                    "Creando NUP [ZSTD MED]", "Verificando NUP [ZSTD MED]", "Copiando NUP [ZSTD MED] a SALIDA",
                    "Creando carpeta NX2-Flow (romfs.bin)"]


def test_build_id_editable(tmp_path):
    """Build ID (TLV 0x0007): por defecto el de exefs/main; si se edita, el NUP lleva el editado."""
    from nupstudio.core.metaedit import build_id_text, parse_build_id
    from nupstudio.core.reader import NupReader
    assert parse_build_id("") is None and build_id_text(parse_build_id("ab cd")) == "ABCD"
    assert len(parse_build_id("AB")) == 32
    with pytest.raises(ValueError):
        parse_build_id("XYZ")
    d = make_dump(tmp_path)
    bid = parse_build_id("0123456789ABCDEF0123456789ABCDEF")
    r = publish_from_raw_folder(d, AppMeta(title="J", build_id=bid), TIDS, str(tmp_path / "a"))
    with NupReader(r.variants[0].published[0]) as rd:
        assert rd.app_meta()[1].build_id == bid
    r2 = publish_from_raw_folder(d, AppMeta(title="J"), TIDS, str(tmp_path / "b"))
    with NupReader(r2.variants[0].published[0]) as rd:
        assert rd.app_meta()[1].build_id != bid                         # sin editar: el del dump


@pytest.mark.parametrize("level", [1, 3, 19])
def test_zstd_levels(tmp_path, level):
    """ZSTD mínima/balanceada/máxima: siempre SPEC v1 (frame con tamaño), se lee bien y va a SALIDA."""
    from nupstudio.core.reader import NupReader
    from nupstudio.core.policy import ZSTD_LEVELS, policy_for
    assert [v[0] for v in ZSTD_LEVELS.values()] == [1, 3, 19]
    assert policy_for("spec", level).zstd_level == level and policy_for("raw", level).zstd_level == 3
    d = make_dump(tmp_path)
    r = publish_from_raw_folder(d, AppMeta(title="J"), TIDS, str(tmp_path / "a"), zstd=True, zstd_level=level)
    assert [v.key for v in r.variants] == ["raw", "spec"]
    suf = {1: "MIN", 3: "MED", 19: "MAX"}[level]
    assert r.variants[1].tag == f"NUP][ZSTD][{suf}"
    assert os.path.isdir(os.path.join(str(tmp_path / "a"), "SALIDA", f"[{TIDS}]", f"[{TIDS}][NUP][ZSTD][{suf}]"))
    with NupReader(r.final_nup[0]) as rd:
        assert rd.stats()["by_codec"][1][0] > 0
        for i in range(len(rd.files)):
            b"".join(rd.iter_file(i, verify=True))


def test_no_base_is_not_prepared(tmp_path):
    """Sin juego base (solo update / solo DLC / update + DLC) no se prepara nada."""
    import shutil
    from nupstudio.core.pipeline import has_base
    from nupstudio.core import format as F
    assert has_base([F.Kind.BASE, F.Kind.UPDATE]) and not has_base([F.Kind.UPDATE, F.Kind.ADDON])
    d = make_dump(tmp_path)
    shutil.rmtree(os.path.join(d, "base"))
    site = str(tmp_path / "a")
    with pytest.raises(ValueError, match="juego base"):
        publish_from_raw_folder(d, AppMeta(title="J"), TIDS, site)
    assert not os.path.exists(os.path.join(site, "TUNEADOS"))


def test_content_labels():
    from types import SimpleNamespace as P
    from nupstudio.core.infofile import content_label
    from nupstudio.core import format as F
    B, U, D = F.Kind.BASE, F.Kind.UPDATE, F.Kind.ADDON
    assert content_label([P(kind=B, version=0)]) == "[GAME]"
    assert content_label([P(kind=B, version=0), P(kind=U, version=65536), P(kind=U, version=131072)]) \
        == "[GAME + UPDATE v131072]"
    assert content_label([P(kind=B, version=0), P(kind=D, version=0)]) == "[GAME + DLCs]"
    assert content_label([P(kind=B, version=0), P(kind=U, version=131072), P(kind=D, version=0)]) \
        == "[GAME + UPDATE v131072 + DLCs]"


def test_info_txt_and_icon_in_parent(tmp_path):
    """TUNEADOS/[TID]/info.txt (cabecera + lista real) e icon.jpg."""
    from nupstudio.core.infofile import read_header
    d = make_dump(tmp_path)
    site = str(tmp_path / "a")
    app = AppMeta(title="Mi Juego", publisher="NUP Studio", display_version="v65536 + DLCs", icon=b"\xff\xd8JPEG")
    r = publish_from_raw_folder(d, app, TIDS, site)
    info = os.path.join(r.root, "info.txt")
    h = read_header(info)
    assert h["TITLE_ID"] == TIDS and h["NOMBRE"] == "Mi Juego"
    assert h["CONTENIDO"] == "[GAME + UPDATE v65536 + DLCs]" and h["UPDATES"] == "v65536"
    assert open(os.path.join(r.root, "icon.jpg"), "rb").read() == b"\xff\xd8JPEG"
    txt = open(info, encoding="utf-8").read()
    assert "[NUP][RAW]" in txt and "[FILES]" not in txt


def test_publicar_for_n_launcher_and_nx2flow(tmp_path):
    """SALIDA/[TID]: [NUP] = el NUP RAW (mismo archivo, enlace) y [FILES] = carpeta nx2-flow con el DLC en aoc/."""
    from nupstudio.core.infofile import read_header
    from test_nx2flow import RomFS
    d = make_dump(tmp_path)
    site = str(tmp_path / "a")
    app = AppMeta(title="Pokémon: Prueba", publisher="NUP Studio", display_version="v65536 + DLCs",
                  icon=b"\xff\xd8JPEG")
    r = publish_from_raw_folder(d, app, TIDS, site)
    root = os.path.join(site, "SALIDA", f"[{TIDS}]")
    assert r.final_root == root
    assert sorted(os.listdir(root)) == [f"[{TIDS}][FILES][NX2-FLOW]", f"[{TIDS}][NUP][RAW]", "icon.jpg", "info.txt"]
    prep = r.variants[0].published[0]
    assert os.path.basename(r.final_nup[0]) == os.path.basename(prep)
    assert os.path.samefile(r.final_nup[0], prep)                           # enlace duro: 0 bytes extra
    game = os.path.join(root, f"[{TIDS}][FILES][NX2-FLOW]", "nx2-flow", "games", "Pokemon - Prueba")       # nombre como lo hace nx2-flow
    assert sorted(os.listdir(game)) == ["aoc", "exefs", "icon.jpg", "info.txt", "romfs.bin"]
    assert os.listdir(os.path.join(game, "aoc")) == ["0400123456789001"]
    assert "main" in os.listdir(os.path.join(game, "exefs"))
    assert "rtld.stub" in os.listdir(os.path.join(game, "exefs"))
    info = open(os.path.join(game, "info.txt"), encoding="utf-8").read()
    assert f"title_id={TIDS.lower()}\n" in info and "title=Pokémon: Prueba\n" in info
    rom = RomFS(open(os.path.join(game, "romfs.bin"), "rb").read())
    base_files = []
    for p in ("base/romfs", "updates/65536/romfs"):
        full = os.path.join(d, p)
        for rt, _x, fs in os.walk(full):
            base_files += [os.path.relpath(os.path.join(rt, f), full).replace(os.sep, "/") for f in fs
                           if f != ".listing"]                              # (resto del volcado: no va)
    assert sorted(rom.walk()) == sorted(set(base_files))                    # base + update; el DLC en aoc/
    h = read_header(os.path.join(root, "info.txt"))
    assert h["CONTENIDO_NUP"].startswith("[GAME + UPDATE v65536 + DLCs]")
    assert h["CONTENIDO_CARPETA"] == "[GAME + UPDATE v65536 + DLCs]   (NX2-Flow)"


def test_verify_cache_and_ensure(tmp_path):
    """Verificación obligatoria: se recuerda por ruta+tamaño+fecha; un NUP dañado no pasa."""
    from nupstudio.core.verifycache import ensure_verified, is_verified, VerifyError
    d = make_dump(tmp_path)
    cache = str(tmp_path / "cache")
    r = publish_from_raw_folder(d, AppMeta(title="J"), TIDS, str(tmp_path / "a"), cache_dir=cache)
    prep = r.variants[0].published[0]
    assert is_verified(cache, prep) and is_verified(cache, r.final_nup[0])   # lo creado ya consta verificado
    bad = str(tmp_path / "bad.nup")
    from nupstudio.core.reader import NupReader
    with NupReader(prep) as rd:
        fr = max(rd.files, key=lambda f: f.extent_size)
        at = fr.extent_offset + fr.extent_size // 2
    data = bytearray(open(prep, "rb").read())
    data[at] ^= 0xFF                                      # un byte dañado dentro de un archivo
    open(bad, "wb").write(bytes(data))
    assert not is_verified(cache, bad)
    with pytest.raises(VerifyError):
        ensure_verified(bad, cache)
    assert not is_verified(cache, bad)                    # lo dañado nunca queda como verificado
    good = str(tmp_path / "good.nup")
    open(good, "wb").write(open(prep, "rb").read())
    ensure_verified(good, cache)
    assert is_verified(cache, good)
    with open(good, "ab") as fh:                          # el archivo cambia -> hay que volver a verificar
        fh.write(b"x")
    assert not is_verified(cache, good)


def test_lz4b_tool_same_folder(tmp_path, monkeypatch):
    """Herramienta LZ4B: desde un NUP, crea «… [LZ4B].nup» en la misma carpeta (verificado). Nada más."""
    import nupstudio.gui.meta_dialog as MD
    monkeypatch.setattr(MD, "app_dir", lambda: str(tmp_path / "app"))
    from nupstudio.gui.pages.tools import lz4b_dest, lz4b_job
    from nupstudio.core.reader import NupReader
    d = make_dump(tmp_path)
    r = publish_from_raw_folder(d, AppMeta(title="J", display_version="v0"), TIDS, str(tmp_path / "a"))
    src = r.variants[0].published[0]
    assert os.path.basename(lz4b_dest(src)) == "J [v0] [LZ4B].nup"
    assert os.path.dirname(lz4b_dest(src)) == os.path.dirname(src)
    assert os.path.basename(lz4b_dest(str(tmp_path / "x.nup"))) == "x [LZ4B].nup"
    res = lz4b_job(src, lz4b_dest(src))
    with NupReader(res.path) as rd:
        assert rd.stats()["by_codec"][2][0] > 0
    assert not os.path.exists(os.path.join(str(tmp_path / "a"), "TUNEADOS", f"[{TIDS}]", f"[{TIDS}][NUP][LZ4B]"))
    with pytest.raises(FileExistsError):
        lz4b_job(src, lz4b_dest(src))


def test_zstd_stream_bounded_output():
    """Un archivo muy comprimible no se descomprime de golpe: trozos de CHUNK como máximo."""
    import zstandard
    from nupstudio.core import reader as R

    class Mem:
        def __init__(self, b):
            self.b = b

        def pread(self, o, n):
            return self.b[o:o + n]

    data = b"\0" * (64 << 20) + b"fin"
    blob = zstandard.ZstdCompressor(level=3, write_content_size=True).compress(data)
    fr = type("FR", (), {"extent_offset": 0, "extent_size": len(blob)})()
    r = R.NupReader.__new__(R.NupReader)
    r.f = Mem(blob)
    sizes = [len(c) for c in r._iter_zstd(fr)]
    assert sum(sizes) == len(data)
    assert max(sizes) <= R.CHUNK


def test_unlz4b_tool_back_to_raw(tmp_path, monkeypatch):
    """Deshacer LZ4B: «… [LZ4B].nup» -> «… [RAW].nup» al lado, mismos archivos (SHA-256) y todo en RAW."""
    import nupstudio.gui.meta_dialog as MD
    monkeypatch.setattr(MD, "app_dir", lambda: str(tmp_path / "app"))
    from nupstudio.gui.pages.tools import lz4b_dest, lz4b_job, raw_dest, unlz4b_job
    from nupstudio.core.reader import NupReader
    d = make_dump(tmp_path)
    r = publish_from_raw_folder(d, AppMeta(title="J", display_version="v0"), TIDS, str(tmp_path / "a"))
    src = r.variants[0].published[0]
    work = tmp_path / "w"
    work.mkdir()
    lz = lz4b_job(src, str(work / "J [v0] [LZ4B].nup")).path
    assert os.path.basename(raw_dest(lz)) == "J [v0] [RAW].nup"
    res = unlz4b_job(lz, raw_dest(lz))
    with NupReader(res.path) as a, NupReader(src) as b:
        assert a.stats()["by_codec"][2][0] == 0 and a.stats()["by_codec"][1][0] == 0
        assert sorted((f.name, f.sha256) for f in a.files) == sorted((f.name, f.sha256) for f in b.files)
    with pytest.raises(FileExistsError):
        unlz4b_job(lz, raw_dest(lz))
    with pytest.raises(ValueError):                       # un NUP sin LZ4B no se «deshace»
        unlz4b_job(res.path, str(work / "otro.nup"))


def test_fat32_publicar_en_partes(tmp_path, monkeypatch):
    """FAT32: en SALIDA, el NUP grande va como carpeta «….nup/» con 00, 01… y romfs.bin como
    carpeta de partes; juntando las partes sale lo mismo que con exFAT. TUNEADOS no cambia."""
    import nupstudio.core.parts as P
    from nupstudio.core.reader import NupReader
    monkeypatch.setattr(P, "FAT32_MAX_FILE", 100_000)        # límites diminutos para la prueba
    monkeypatch.setattr(P, "FAT32_PART_SIZE", 300_000)
    monkeypatch.setattr(P, "ROMFS_PART_SIZE", 250_000)
    import nupstudio.core.archive as A
    monkeypatch.setattr(A, "FAT32_PART_SIZE", 300_000)
    d = make_dump(tmp_path)
    app = AppMeta(title="J", display_version="v0")
    ex = publish_from_raw_folder(d, app, TIDS, str(tmp_path / "ex"))
    fa = publish_from_raw_folder(d, app, TIDS, str(tmp_path / "fa"), fat32=True)

    def joined(folder):
        names = sorted(os.listdir(folder))
        assert names == [f"{i:02d}" for i in range(len(names))] and len(names) > 1
        return b"".join(open(os.path.join(folder, n), "rb").read() for n in names)

    nup_dir = fa.final_nup[0]
    assert os.path.isdir(nup_dir) and nup_dir.endswith(".nup")
    assert joined(nup_dir) == open(ex.final_nup[0], "rb").read()
    with NupReader(nup_dir) as r:                             # el lector también lo abre así
        assert r.files
    rom_ex = os.path.join(ex.final_folder[0], "romfs.bin")
    rom_fa = os.path.join(fa.final_folder[0], "romfs.bin")
    assert os.path.isdir(rom_fa) and joined(rom_fa) == open(rom_ex, "rb").read()
    assert os.path.isfile(fa.variants[0].published[0])        # TUNEADOS: un solo archivo, como siempre
    info = open(os.path.join(fa.final_root, "info.txt"), encoding="utf-8").read()
    assert "TARJETA_SD: FAT32" in info


def test_verify_folder(tmp_path):
    """Verificar carpeta: estructura + lectura entera de cada archivo; cuenta todos los bytes."""
    from nupstudio.core.checkraw import verify_folder
    d = make_dump(tmp_path)
    seen = []
    errs, warns = verify_folder(d, progress=seen.append)
    assert errs == []
    total = sum(os.path.getsize(os.path.join(r, f)) for r, _x, fs in os.walk(d) for f in fs)
    assert seen[-1][:2] == (total, total)
    _write(os.path.join(d, "base", "juego.nsp"), b"PFS0")           # contenedor dentro: no es RAW
    errs, _w = verify_folder(d)
    assert errs


def test_clean_rehace_todo(tmp_path):
    """clean=True (Extraer NUP): lo que hubiera de ese Title ID en TUNEADOS y SALIDA se borra y se rehace."""
    d = make_dump(tmp_path)
    site = str(tmp_path / "s")
    app = AppMeta(title="J", display_version="v0")
    r1 = publish_from_raw_folder(d, app, TIDS, site, zstd=True, zstd_level=19)
    extra = os.path.join(r1.final_root, "resto_de_antes.txt")
    open(extra, "w").close()
    with pytest.raises(FileExistsError):                       # sin clean: no se pisa nada
        publish_from_raw_folder(d, app, TIDS, site)
    r2 = publish_from_raw_folder(d, app, TIDS, site, clean=True)
    assert not os.path.exists(extra)
    assert not os.path.exists(os.path.join(r2.final_root, f"[{TIDS}][NUP][ZSTD][MAX]"))
    assert not r2.final_folder_skipped


def test_clean_cancelado_no_deja_nada(tmp_path):
    """clean=True y se cancela a mitad: no queda nada de ese Title ID (ni lo viejo ni lo nuevo a medias)."""
    from nupstudio.core.writer import Cancelled
    d = make_dump(tmp_path)
    site = str(tmp_path / "s")
    app = AppMeta(title="J", display_version="v0")
    publish_from_raw_folder(d, app, TIDS, site)
    calls = [0]

    def cancel_later():
        calls[0] += 1
        return calls[0] > 5
    with pytest.raises((Cancelled, InterruptedError)):
        publish_from_raw_folder(d, app, TIDS, site, clean=True, zstd=True, cancelled=cancel_later)
    for area in ("TUNEADOS", "SALIDA"):
        assert not os.path.exists(os.path.join(site, area, f"[{TIDS}]"))


def test_crear_nup_siempre_limpio(tmp_path, monkeypatch):
    """Crear NUP: se rehace todo (también el NUP junto a la carpeta); si se cancela, no queda nada."""
    import nupstudio.gui.meta_dialog as MD
    monkeypatch.setattr(MD, "app_dir", lambda: str(tmp_path / "app"))
    from nupstudio.gui.pages.pack import pack_job
    from nupstudio.core.writer import Cancelled
    d = make_dump(tmp_path)
    site = str(tmp_path / "s")
    out = str(tmp_path / "J [v0] [RAW].nup")
    app = AppMeta(title="J", display_version="v0")
    pack_job(d, out, app, True, 19, False, "single", TIDS, None, site)
    pr = pack_job(d, out, app, False, None, False, "single", TIDS, None, site)   # otra vez: sin errores
    assert os.path.isfile(pr.local_nups[0].path)
    assert not os.path.exists(os.path.join(site, "SALIDA", f"[{TIDS}]", f"[{TIDS}][NUP][ZSTD][MAX]"))
    n = [0]
    with pytest.raises((Cancelled, InterruptedError)):
        pack_job(d, out, app, False, None, False, "single", TIDS, None, site,
                 cancelled=lambda: (n.__setitem__(0, n[0] + 1), n[0] > 5)[1])
    assert not os.path.exists(out)
    for area in ("TUNEADOS", "SALIDA"):
        assert not os.path.exists(os.path.join(site, area, f"[{TIDS}]"))


def test_salida_carpeta_raw_sin_nx2flow(tmp_path, monkeypatch):
    """Sin el check NX2-FLOW: SALIDA lleva el NUP elegido y la carpeta RAW tal cual (base/ updates/ dlc/),
    enlazada; con FAT32, lo que pase de 4 GiB va en partes. TUNEADOS no cambia."""
    from nupstudio.core.infofile import read_header
    d = make_dump(tmp_path)
    app = AppMeta(title="Pokémon: Prueba", display_version="v0")
    r = publish_from_raw_folder(d, app, TIDS, str(tmp_path / "s"), zstd=True, nx2flow=False)
    root = r.final_root
    assert sorted(os.listdir(root)) == [f"[{TIDS}][FILES][RAW]", f"[{TIDS}][NUP][ZSTD][MED]", "info.txt"]
    game = os.path.join(root, f"[{TIDS}][FILES][RAW]", "Pokemon - Prueba")
    want = sorted(os.path.relpath(os.path.join(rt, f), d) for sub in ("base", "updates", "dlc")
                  for rt, _x, fs in os.walk(os.path.join(d, sub)) for f in fs)
    got = sorted(os.path.relpath(os.path.join(rt, f), game) for rt, _x, fs in os.walk(game) for f in fs)
    assert got == want
    for rel in want:
        assert os.path.samefile(os.path.join(d, rel), os.path.join(game, rel))     # enlace: no ocupa más
    assert r.variants[0].tag == "NUP][RAW" and os.path.isfile(r.variants[0].published[0])
    assert read_header(os.path.join(root, "info.txt"))["CONTENIDO_CARPETA"].endswith("(RAW)")

    import nupstudio.core.parts as P
    monkeypatch.setattr(P, "FAT32_MAX_FILE", 1000)
    import nupstudio.core.archive as A
    monkeypatch.setattr(A, "FAT32_PART_SIZE", 64_000)
    fa = publish_from_raw_folder(d, app, TIDS, str(tmp_path / "f"), fat32=True, nx2flow=False)
    game = os.path.join(fa.final_root, f"[{TIDS}][FILES][RAW]", "Pokemon - Prueba")
    big = [rel for rel in want if os.path.getsize(os.path.join(d, rel)) > 1000]
    assert big
    for rel in big:
        part_dir = os.path.join(game, rel)
        assert os.path.isdir(part_dir)
        data = b"".join(open(os.path.join(part_dir, n), "rb").read() for n in sorted(os.listdir(part_dir)))
        assert data == open(os.path.join(d, rel), "rb").read()


def test_salida_lz4b(tmp_path):
    """Compresión LZ4B: a SALIDA va [NUP][LZ4B]; TUNEADOS sigue con el RAW."""
    from nupstudio.core.reader import NupReader
    d = make_dump(tmp_path)
    r = publish_from_raw_folder(d, AppMeta(title="J", display_version="v0"), TIDS, str(tmp_path / "s"), lz4b=True)
    assert sorted(os.listdir(r.final_root)) == [f"[{TIDS}][FILES][NX2-FLOW]", f"[{TIDS}][NUP][LZ4B]", "info.txt"]
    assert r.variants[0].tag == "NUP][RAW" and r.final_nup[0].endswith("[LZ4B].nup")
    with NupReader(r.final_nup[0]) as rd:
        assert rd.files


def test_salida_solo_nup_o_solo_carpeta(tmp_path):
    """Casillas NUP / Carpeta: sin marcar, eso no va a SALIDA; TUNEADOS sigue con su NUP RAW."""
    from nupstudio.core.infofile import read_header
    d = make_dump(tmp_path)
    app = AppMeta(title="J", display_version="v0")
    r = publish_from_raw_folder(d, app, TIDS, str(tmp_path / "a"), zstd=True, want_folder=False)
    assert sorted(os.listdir(r.final_root)) == [f"[{TIDS}][NUP][ZSTD][MED]", "info.txt"]
    h = read_header(os.path.join(r.final_root, "info.txt"))
    assert "CONTENIDO_NUP" in h and "CONTENIDO_CARPETA" not in h
    r = publish_from_raw_folder(d, app, TIDS, str(tmp_path / "b"), zstd=True, want_nup=False, nx2flow=False)
    assert sorted(os.listdir(r.final_root)) == [f"[{TIDS}][FILES][RAW]", "info.txt"]
    assert [v.key for v in r.variants] == ["raw"] and os.path.isfile(r.variants[0].published[0])
    h = read_header(os.path.join(r.final_root, "info.txt"))
    assert "CONTENIDO_NUP" not in h and h["CONTENIDO_CARPETA"].endswith("(RAW)")


def test_salida_todas(tmp_path):
    """«TODAS»: a SALIDA van todos los NUP (RAW, ZSTD MIN/MED/MAX, LZ4B) y las tres carpetas."""
    from nupstudio.core.infofile import read_header
    from nupstudio.core.pipeline import ALL_FOLDERS, ALL_FORMATS
    from nupstudio.core.reader import NupReader
    d = make_dump(tmp_path)
    r = publish_from_raw_folder(d, AppMeta(title="J", display_version="v0"), TIDS, str(tmp_path / "s"),
                                formats=ALL_FORMATS, folders=ALL_FOLDERS)
    assert sorted(os.listdir(r.final_root)) == sorted(
        [f"[{TIDS}][NUP][RAW]", f"[{TIDS}][NUP][ZSTD][MIN]", f"[{TIDS}][NUP][ZSTD][MED]", f"[{TIDS}][NUP][ZSTD][MAX]",
         f"[{TIDS}][NUP][LZ4B]", f"[{TIDS}][FILES][NX2-FLOW]", f"[{TIDS}][FILES][N-LAUNCHER]",
         f"[{TIDS}][FILES][RAW]", "info.txt"])
    assert [t for t, _p in r.final_nups] == ["NUP][RAW", "NUP][ZSTD][MIN", "NUP][ZSTD][MED", "NUP][ZSTD][MAX",
                                             "NUP][LZ4B"]
    assert os.listdir(os.path.join(r.root)) == [f"[{TIDS}][NUP][RAW]", "info.txt"] or \
        sorted(os.listdir(r.root)) == sorted([f"[{TIDS}][NUP][RAW]", "info.txt", "icon.jpg"])   # TUNEADOS: solo RAW
    for _t, paths in r.final_nups:
        with NupReader(paths[0]) as rd:
            assert rd.files
    h = read_header(os.path.join(r.final_root, "info.txt"))
    assert "ZSTD MAX" in h["CONTENIDO_NUP"] and "LZ4B" in h["CONTENIDO_NUP"] and "(RAW)" in h["CONTENIDO_CARPETA"]


def test_switch1_completo(tmp_path, monkeypatch):
    """Un dump de Switch 1 (Title ID 0100…): mismo formato NUP v1, todo el camino igual (sin probar en consola)."""
    import test_core as C
    from nupstudio.core.ops import verify
    from nupstudio.core.pipeline import ALL_FOLDERS, ALL_FORMATS
    from nupstudio.core.reader import NupReader
    from nupstudio.core.sources import discover
    tid1 = 0x0100ABCD12340000
    monkeypatch.setattr(C, "TID", tid1)
    d = C.make_dump(tmp_path)
    os.rename(os.path.join(d, "dlc", "0400123456789001"), os.path.join(d, "dlc", "0100ABCD12341001"))
    pkgs = discover(d)
    assert {f"{p.title_id:016X}"[:4] for p in pkgs} == {"0100"}
    r = publish_from_raw_folder(d, AppMeta(title="Juego S1", display_version="v1"), f"{tid1:016X}",
                                str(tmp_path / "s"), formats=ALL_FORMATS, folders=ALL_FOLDERS)
    for _t, paths in r.final_nups:
        with NupReader(paths[0]) as rd:
            assert not verify(rd)                      # sin errores
    info = open(os.path.join(r.final_folders[0][1][0], "info.txt"), encoding="utf-8").read()
    assert "0100ABCD12340000" in info.upper()


def test_salida_lista_para_la_sd(tmp_path):
    """Cada carpeta de SALIDA para la consola lleva la ruta exacta de la SD: nx2-flow/games/… (se pega en la raíz)."""
    from nupstudio.core.pipeline import ALL_FOLDERS
    d = make_dump(tmp_path)
    r = publish_from_raw_folder(d, AppMeta(title="Juego"), TIDS, str(tmp_path / "a"),
                                formats=[("raw", 0), ("lz4b", 0)], folders=ALL_FOLDERS)
    for tag, paths in r.final_nups:
        top = os.path.join(r.final_root, f"[{TIDS}][{tag}]")
        assert os.listdir(top) == ["nx2-flow"] and os.listdir(os.path.join(top, "nx2-flow")) == ["games"]
        assert all(os.path.dirname(p) == os.path.join(top, "nx2-flow", "games") for p in paths)
    nx2 = os.path.join(r.final_root, f"[{TIDS}][FILES][NX2-FLOW]")
    assert os.listdir(os.path.join(nx2, "nx2-flow", "games")) == ["Juego"]
    raw = os.path.join(r.final_root, f"[{TIDS}][FILES][RAW]")
    assert os.listdir(raw) == ["Juego"]                       # la RAW no es para la consola: igual que antes
