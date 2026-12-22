"""Switch 1: NSP / NSZ / XCI / XCZ -> carpeta RAW -> NUP, con claves y juegos de mentira."""
import os
import shutil

import pytest

from nupstudio.core.nx1 import Nx1Error
from nupstudio.core.nx1 import keys as K
from nupstudio.core.nx1.convert import scan, to_raw
from nupstudio.core.nx1.fs import open_container
from nupstudio.core.sources import discover

import nx1_fake as X

APP = 0x0100ABCD12340000
UPD = APP | 0x800
DLC = APP + 0x1001


def _nso(tag: bytes) -> bytes:
    return b"NSO0" + bytes(0x5C) + tag.ljust(0x20, b"\0") + bytes(0x40)


def _npdm(tid: int) -> bytes:
    import struct
    d = bytearray(0x200)
    d[:4] = b"META"
    d[0x0C] = 1
    struct.pack_into("<I", d, 0x70, 0x100)
    d[0x100:0x104] = b"ACI0"
    struct.pack_into("<Q", d, 0x110, tid)
    return bytes(d)


def _nacp(name: str, ver: str) -> bytes:
    d = bytearray(0x4000)
    d[0:len(name)] = name.encode()
    d[0x200:0x200 + 3] = b"Pub"
    d[0x3060:0x3060 + len(ver)] = ver.encode()
    return bytes(d)


def _cid(i: int) -> bytes:
    return bytes([i]) * 16


def build_game(tmp, keys, with_update=True, with_dlc=True, rights=False):
    """Devuelve {nombre de archivo: bytes} de un NSP de juego base, uno de update y uno de DLC."""
    t = str(tmp)
    big = X.rnd(300_000)
    base_rom = X.romfs(os.path.join(t, "rb"), {"data/big.bin": big, "data/a.txt": b"base A", "b.txt": b"base B"})
    exefs = X.pfs0({"main": _nso(b"BASE"), "main.npdm": _npdm(APP), "rtld": b"RTLD"})
    tk = X.rnd(16) if rights else None
    rid = (APP.to_bytes(8, "big") + bytes(7) + b"\x02") if rights else None
    prog = X.nca(keys, 0, APP, [X.Sec("pfs0", exefs), X.Sec("romfs", base_rom)], rights=rid, title_key=tk)
    ctrl_rom = X.romfs(os.path.join(t, "rc"), {"control.nacp": _nacp("Juego S1", "1.0.0"),
                                                "icon_AmericanEnglish.dat": b"\xff\xd8JPEGICON"})
    ctrl = X.nca(keys, 2, APP, [X.Sec("romfs", ctrl_rom)])
    meta = X.nca(keys, 1, APP, [X.Sec("pfs0", X.pfs0({"Application_0100abcd12340000.cnmt": X.cnmt(
        APP, 0, 0x80, UPD, [(_cid(1), 1), (_cid(2), 3)])}))])
    files = {_cid(1).hex() + ".nca": prog, _cid(2).hex() + ".nca": ctrl, _cid(3).hex() + ".cnmt.nca": meta}
    if rights:
        files[rid.hex() + ".tik"] = X.ticket(keys, rid, tk, 2)
    out = {"base.nsp": X.pfs0(files)}
    if with_update:
        new_rom = X.romfs(os.path.join(t, "ru"), {"data/big.bin": big, "data/a.txt": b"update A!",
                                                   "b.txt": b"base B", "c.txt": b"nuevo"})
        v, b = new_rom.find(big), base_rom.find(big)
        uexe = X.pfs0({"main": _nso(b"UPD"), "main.npdm": _npdm(APP)})
        uprog = X.bktr_nca(keys, UPD, uexe, new_rom, base_rom, (v, b, len(big)))
        uctrl = X.nca(keys, 2, UPD, [X.Sec("romfs", X.romfs(os.path.join(t, "ruc"), {
            "control.nacp": _nacp("Juego S1", "1.2.0"), "icon_AmericanEnglish.dat": b"\xff\xd8NEWICON"}))])
        umeta = X.nca(keys, 1, UPD, [X.Sec("pfs0", X.pfs0({"Patch.cnmt": X.cnmt(
            UPD, 131072, 0x81, APP, [(_cid(4), 1), (_cid(5), 3)])}))])
        out["update.nsp"] = X.pfs0({_cid(4).hex() + ".nca": uprog, _cid(5).hex() + ".nca": uctrl,
                                    _cid(6).hex() + ".cnmt.nca": umeta})
        out["_new_rom"] = new_rom
    if with_dlc:
        drom = X.romfs(os.path.join(t, "rd"), {"dlc/extra.bin": b"DLC DATA" * 100})
        dnca = X.nca(keys, 4, DLC, [X.Sec("romfs", drom)])
        dmeta = X.nca(keys, 1, DLC, [X.Sec("pfs0", X.pfs0({"AddOn.cnmt": X.cnmt(DLC, 0, 0x82, APP, [(_cid(7), 2)])}))])
        out["dlc.nsp"] = X.pfs0({_cid(7).hex() + ".nca": dnca, _cid(8).hex() + ".cnmt.nca": dmeta})
    return out


def _write(tmp, files):
    paths = []
    for n, b in files.items():
        if n.startswith("_"):
            continue
        p = os.path.join(str(tmp), n)
        with open(p, "wb") as fh:
            fh.write(b)
        paths.append(p)
    return paths


@pytest.fixture
def site(tmp_path):
    keys = X.FakeKeys()
    s = tmp_path / "app"
    s.mkdir()
    keys.write(str(s))
    return str(s), keys


def test_claves_en_KEYS(tmp_path):
    ok, msg = K.status(str(tmp_path))
    assert not ok and "KEYS" in msg
    with pytest.raises(Nx1Error):
        K.load(str(tmp_path))
    keys = X.FakeKeys()
    keys.write(str(tmp_path))
    k = K.load(str(tmp_path))
    assert k.header_key == keys.header_key and k.area_key(0, 3) == keys.kaek[3] and k.title_kek(1) == keys.titlekek[1]
    with pytest.raises(Nx1Error, match="más nuevas"):
        k.area_key(0, 12)
    assert K.status(str(tmp_path))[0]


def test_nsp_base_update_dlc_a_raw(site, tmp_path):
    s, keys = site
    files = build_game(tmp_path / "w", keys)
    os.makedirs(tmp_path / "w", exist_ok=True)
    paths = _write(tmp_path, files)
    k = K.load(s)
    games, warns = scan(paths, k, str(tmp_path / "work"))
    assert not warns, warns
    [g] = games
    assert g.ok and g.app_id == APP and g.patch.version == 131072 and [a.title_id for a in g.addons] == [DLC]
    assert g.title == "Juego S1" and g.display_version == "1.2.0" and g.icon == b"\xff\xd8NEWICON"   # el de la update
    out = to_raw(g, k, str(tmp_path / "raw"), str(tmp_path / "work"))
    r = lambda *p: open(os.path.join(out, *p), "rb").read()                    # noqa: E731
    assert r("base", "exefs", "main").startswith(b"NSO0") and b"BASE" in r("base", "exefs", "main")
    assert r("base", "romfs", "data", "a.txt") == b"base A"
    up = os.path.join("updates", "131072")
    assert b"UPD" in r(up, "exefs", "main")
    assert r(up, "romfs", "data", "a.txt") == b"update A!" and r(up, "romfs", "c.txt") == b"nuevo"
    assert r(up, "romfs", "data", "big.bin") == r("base", "romfs", "data", "big.bin")   # leído del juego base
    assert r(up, "romfs", "b.txt") == b"base B"
    assert r("dlc", f"{DLC:016x}", "romfs", "dlc", "extra.bin") == b"DLC DATA" * 100
    assert r("control.nacp")[:8] == b"Juego S1" and r("icon.jpg") == b"\xff\xd8NEWICON"
    kinds = sorted((int(p.kind), p.version) for p in discover(out))
    assert kinds == [(0, 0), (1, 131072), (2, 0)]
    assert not os.listdir(tmp_path / "work") if os.path.isdir(tmp_path / "work") else True


def test_ticket_title_key_y_xci(site, tmp_path):
    s, keys = site
    files = build_game(tmp_path / "w", keys, with_update=False, with_dlc=False, rights=True)
    os.makedirs(tmp_path / "w", exist_ok=True)
    # el mismo juego en XCI (sin ticket: la title key viene de KEYS\title.keys)
    inner = {}
    nsp = files["base.nsp"]
    p = tmp_path / "tmp.nsp"
    p.write_bytes(nsp)
    src, entries, kind = open_container(str(p))
    assert kind == "nsp"
    tik = None
    for e in entries:
        blob = src.read(e.offset, e.size)
        if e.name.endswith(".tik"):
            tik = (e.name, blob)
        else:
            inner[e.name] = blob
    src.close()
    (tmp_path / "juego.xci").write_bytes(X.xci(inner))
    k = K.load(s)
    games, warns = scan([str(tmp_path / "juego.xci")], k, str(tmp_path / "work"))
    assert games[0].problems and "title key" in games[0].problems[0]          # sin ticket ni title.keys
    from nupstudio.core.nx1.convert import parse_ticket
    rid, enc = parse_ticket(tik[1])
    keys.write(s)
    with open(os.path.join(s, "KEYS", "title.keys"), "w") as fh:
        fh.write(f"{rid.hex()} = {enc.hex()}\n")
    k = K.load(s)
    games, warns = scan([str(tmp_path / "juego.xci")], k, str(tmp_path / "work"))
    assert games[0].ok and games[0].title == "Juego S1", (games[0].problems, warns)
    out = to_raw(games[0], k, str(tmp_path / "raw"), str(tmp_path / "work"))
    assert open(os.path.join(out, "base", "romfs", "data", "a.txt"), "rb").read() == b"base A"
    # y desde el NSP, con su ticket
    games, warns = scan([str(p)], K.load(s), str(tmp_path / "work"))
    assert games[0].ok


@pytest.mark.parametrize("block", [False, True])
def test_nsz_igual_que_el_nca(site, tmp_path, block):
    s, keys = site
    files = build_game(tmp_path / "w", keys, with_update=False, with_dlc=False)
    os.makedirs(tmp_path / "w", exist_ok=True)
    p = tmp_path / "base.nsp"
    p.write_bytes(files["base.nsp"])
    src, entries, _k = open_container(str(p))
    nsz = {}
    for e in entries:
        blob = src.read(e.offset, e.size)
        if e.name.endswith(".nca") and ".cnmt." not in e.name:
            nsz[e.name[:-4] + ".ncz"] = X.to_ncz(keys, blob, block=block)
            # el NCZ se deshace en el mismo NCA, byte a byte
            from nupstudio.core.nx1.fs import Source
            from nupstudio.core.nx1.ncz import to_nca
            q = tmp_path / ("x" + e.name[:-4] + ".ncz")
            q.write_bytes(nsz[e.name[:-4] + ".ncz"])
            to_nca(Source(str(q)), str(tmp_path / "back.nca"))
            assert (tmp_path / "back.nca").read_bytes() == blob
        else:
            nsz[e.name] = blob
    src.close()
    (tmp_path / "juego.nsz").write_bytes(X.pfs0(nsz))
    k = K.load(s)
    games, warns = scan([str(tmp_path / "juego.nsz")], k, str(tmp_path / "work"))
    assert games[0].ok and games[0].title == "Juego S1", warns
    out = to_raw(games[0], k, str(tmp_path / "raw"), str(tmp_path / "work"))
    assert open(os.path.join(out, "base", "romfs", "data", "a.txt"), "rb").read() == b"base A"
    assert not [f for f in os.listdir(tmp_path / "work") if f.endswith(".nca")]     # temporales fuera


def test_sin_base_no_se_convierte(site, tmp_path):
    s, keys = site
    files = build_game(tmp_path / "w", keys)
    os.makedirs(tmp_path / "w", exist_ok=True)
    paths = [x for x in _write(tmp_path, files) if not x.endswith("base.nsp")]
    games, _w = scan(paths, K.load(s), str(tmp_path / "work"))
    assert len(games) == 1 and not games[0].ok and "base" in games[0].problems[0]
    with pytest.raises(Nx1Error):
        to_raw(games[0], K.load(s), str(tmp_path / "raw"), str(tmp_path / "work"))


def test_claves_de_otra_consola(site, tmp_path):
    s, keys = site
    files = build_game(tmp_path / "w", keys, with_update=False, with_dlc=False)
    os.makedirs(tmp_path / "w", exist_ok=True)
    paths = _write(tmp_path, files)
    X.FakeKeys().write(s)                                       # otras claves
    games, warns = scan(paths, K.load(s), str(tmp_path / "work"))
    assert not games and warns and "prod.keys" in warns[0]


def test_de_nsp_a_nup(site, tmp_path):
    """Todo el camino: NSP -> RAW -> NUP RAW verificado, con base + update + DLC."""
    from nupstudio.core.metaedit import AppMeta
    from nupstudio.core.ops import verify
    from nupstudio.core.pipeline import publish_from_raw_folder
    from nupstudio.core.reader import NupReader
    s, keys = site
    files = build_game(tmp_path / "w", keys)
    os.makedirs(tmp_path / "w", exist_ok=True)
    k = K.load(s)
    games, _w = scan(_write(tmp_path, files), k, str(tmp_path / "work"))
    out = to_raw(games[0], k, str(tmp_path / "raw"), str(tmp_path / "work"))
    r = publish_from_raw_folder(out, AppMeta(title=games[0].title, display_version="v131072 + DLCs"),
                                games[0].tid, s, formats=[("raw", 0)], folders=[])
    with NupReader(r.final_nups[0][1][0]) as rd:
        assert not verify(rd)
        assert sorted(int(p.rec.kind) for p in rd.packages) == [0, 1, 2]


def test_pestana_convierte_y_limpia(site, tmp_path):
    """convert_job (lo que hace el botón): SALIDA y TUNEADOS como Crear NUP, y nada temporal al acabar."""
    from nupstudio.gui.pages.convert import convert_job, scan_job, work_dir
    s, keys = site
    files = build_game(tmp_path / "w", keys)
    os.makedirs(tmp_path / "w", exist_ok=True)
    games, _w = scan_job(s, _write(tmp_path, files))
    choice = {"formats": [("raw", 0)], "folders": [True], "want_nup": True, "want_folder": True, "fat32": False}
    [(g, pr, err)] = convert_job(s, games, choice)
    assert err is None, err
    tid = f"{APP:016X}"
    salida = os.path.join(s, "SALIDA", f"[{tid}]")
    assert sorted(os.listdir(salida)) == [f"[{tid}][FILES][NX2-FLOW]", f"[{tid}][NUP][RAW]", "icon.jpg", "info.txt"]
    game = os.path.join(salida, f"[{tid}][FILES][NX2-FLOW]", "nx2-flow", "games", "Juego S1")
    assert os.listdir(os.path.join(game, "aoc")) == [f"{DLC:016x}"]
    nup = os.listdir(os.path.join(salida, f"[{tid}][NUP][RAW]", "nx2-flow", "games"))[0]
    assert nup.startswith("Juego S1 [v131072 + DLCs]")
    assert os.path.isdir(os.path.join(s, "TUNEADOS", f"[{tid}]"))
    assert not os.path.exists(work_dir(s))


def test_caratulas_compuestas(tmp_path):
    """Portada y caja compuestas (icono, nombre y editor) en nx2-flow/covers de cada carpeta de consola."""
    import io
    from types import SimpleNamespace
    from PIL import Image
    from nupstudio.core import covers as CV
    salida = tmp_path / "SALIDA" / "[T]"
    nup = salida / "[T][NUP][RAW]" / "nx2-flow" / "games" / "Juego.nup"
    fold = salida / "[T][FILES][NX2-FLOW]" / "nx2-flow" / "games" / "Juego"
    raw = salida / "[T][FILES][RAW]" / "Juego"
    for p in (nup.parent, fold, raw):
        p.mkdir(parents=True)
    nup.write_bytes(b"x")
    pr = SimpleNamespace(final_nups=[("NUP][RAW", [str(nup)])],
                         final_folders=[("FILES][NX2-FLOW", [str(fold)]), ("FILES][RAW", [str(raw)])])
    tid = "0100abcd12340000"
    ib = io.BytesIO()
    Image.new("RGB", (256, 256), (200, 30, 40)).save(ib, "JPEG")
    assert CV.add_to_salida(pr, tid, ib.getvalue(), "Juego S1", "NUP Studio")
    for top in ("[T][NUP][RAW]", "[T][FILES][NX2-FLOW]"):
        cov = salida / top / "nx2-flow" / "covers"
        assert Image.open(cov / "0100ABCD12340000.jpg").size == CV.FRONT_SIZE
        assert Image.open(cov / "full" / "0100ABCD12340000.jpg").size == CV.FULL_SIZE
        assert not (cov / "ids.txt").exists()
    assert not (salida / "[T][FILES][RAW]" / "covers").exists()
    assert not CV.add_to_salida(pr, tid, None, "", "x")                 # sin icono ni nombre: nada

    # banner puesto a mano (CARATULAS\\banner): se ajusta a 2:1 y va por delante del de la eShop
    site_dir = tmp_path / "site"
    tall = io.BytesIO()
    Image.new("RGB", (300, 1000), (0, 90, 200)).save(tall, "PNG")
    out = CV.save_manual(str(site_dir), tid, "banner", tall.getvalue())
    assert Image.open(io.BytesIO(out)).size == CV.BANNER_SIZE
    assert CV.banner_for(tid, None, str(site_dir)) == out
    CV.save_manual(str(site_dir), tid, "banner", None)
    assert CV.banner_for(tid, None, str(site_dir)) is None
    # cambiar la de lo que ya está en SALIDA sin rehacer: salida_dirs encuentra las de la consola
    (site_dir / "SALIDA").mkdir()
    shutil.copytree(salida, site_dir / "SALIDA" / "[0100ABCD12340000]")
    dirs = CV.salida_dirs(str(site_dir), tid)
    assert len(dirs) == 2 and all(d.endswith("nx2-flow") for d in dirs)


def test_nombre_de_relleno_en_el_nacp(site, tmp_path):
    """Algunos juegos traen en la v0 un NACP con «x» de nombre: se usa el del archivo y se arregla el NACP."""
    from nupstudio.core.meta import parse_nacp
    from nupstudio.core.nx1.convert import best_name, name_from_file
    assert best_name({"en-us": "x", "ja": "ゲームの名前"}) == "ゲームの名前" and best_name({"en-us": "x"}) == ""
    assert name_from_file(r"C:\\j\\The Invincible [01001C70249B8000][v0] (EU).nsp") == "The Invincible"
    assert name_from_file("01001C70249B8000.nsp") == ""
    s, keys = site
    orig = X.cnmt
    files = build_game(tmp_path / "w", keys, with_update=False, with_dlc=False)
    assert orig is X.cnmt
    # el mismo juego, con «x» en el NACP
    global _nacp
    real = _nacp
    try:
        _nacp = lambda name, ver: real("x", ver)                                   # noqa: E731
        files = build_game(tmp_path / "w2", keys, with_update=False, with_dlc=False)
    finally:
        _nacp = real
    os.makedirs(tmp_path / "w2", exist_ok=True)
    p = tmp_path / "Juego Bonito [0100ABCD12340000][v0].nsp"
    p.write_bytes(files["base.nsp"])
    [g], _w = scan([str(p)], K.load(s), str(tmp_path / "work"))
    assert g.title == "Juego Bonito" and g.title_guessed and g.title_from == "file"
    assert parse_nacp(g.nacp)["titles"]["en-us"] == "Juego Bonito"
    [g], _w = scan([str(p)], K.load(s), str(tmp_path / "work"), lookup=lambda tid: "Nombre eShop")   # primero la eShop
    assert g.title == "Nombre eShop" and g.title_from == "eshop"
    assert parse_nacp(g.nacp)["titles"]["en-us"] == "Nombre eShop"


def test_almacenamiento_comprimido_lz4():
    """CompressedStorage de los NCA nuevos: trozos sin comprimir, a ceros y en LZ4, con su tabla al final."""
    import struct
    import lz4.block
    from nupstudio.core.nx1.nca import _Compressed
    a, b, c = X.rnd(5000), bytes(3000), (b"hola " * 4000)
    zc = lz4.block.compress(c, store_size=False)
    phys = a + zc
    ents = [(0, 0, 0, 0, 0, len(a)), (len(a), 0, 1, 0, 0, 0), (len(a) + len(b), len(a), 3, 0, 0, len(zc))]
    vsize = len(a) + len(b) + len(c)
    node = (struct.pack("<IIQ", 0, 1, vsize) + struct.pack("<q", 0)).ljust(0x4000, b"\0")
    bucket = struct.pack("<IIq", 0, len(ents), vsize) + b"".join(struct.pack("<qqBbHI", *e) for e in ents)
    table_at = len(phys)
    data = phys + node + bucket.ljust(0x4000, b"\0")
    cs = _Compressed(lambda at, n: data[at:at + n], table_at, 0x8000, len(ents))
    assert cs.read(0, vsize) == a + b + c
    assert cs.read(len(a) - 10, 20) == a[-10:] + bytes(10)
    assert cs.read(vsize - 7, 100) == c[-7:]


def test_bases_de_datos_al_abrir(tmp_path, monkeypatch):
    """titledb solo se baja si falta o tiene más de una semana."""
    import time
    from nupstudio.core import dbupdate, metasearch
    calls = []
    monkeypatch.setattr(metasearch, "titledb_update", lambda c, r: calls.append("titledb") or 5)
    c = str(tmp_path)
    assert dbupdate.update_all(c, "ES.es") == {"titledb": 5}
    (tmp_path / "titledb_ES.es.idx.json").write_text("{}")
    calls.clear()
    assert dbupdate.update_all(c, "ES.es") == {} and calls == []
    old = time.time() - 8 * 86400
    os.utime(tmp_path / "titledb_ES.es.idx.json", (old, old))
    assert dbupdate.update_all(c, "ES.es") == {"titledb": 5}


def test_editor_en_nacp_e_icono_eshop(tmp_path, monkeypatch):
    """Al convertir, el editor también va dentro del NACP; el icono de la eShop solo si el juego no trae."""
    from nupstudio.core import covers as CV, metasearch
    from nupstudio.core.meta import parse_nacp
    from nupstudio.core.nx1.convert import set_publisher
    nacp = bytearray(0x4000)
    nacp[0:9] = b"Mi juego!"
    nacp[0x200:0x209] = b"Estudio X"
    out = set_publisher(bytes(nacp), "NUP Studio")
    assert parse_nacp(out)["publisher"] == "NUP Studio"
    assert out[0x300:0x600] == bytes(0x300)                                     # idiomas sin nombre: igual
    import io
    from types import SimpleNamespace
    from PIL import Image
    png = io.BytesIO()
    Image.new("RGB", (300, 200), (1, 2, 3)).save(png, "PNG")
    monkeypatch.setattr(metasearch, "nintendo_by_title_id",
                        lambda tid, c, l: [SimpleNamespace(icon_url="http://x/i.png", banner_url="")])
    got = CV.eshop_icon("0100ABCD12340000", str(tmp_path), get=lambda u: png.getvalue())
    assert Image.open(io.BytesIO(got)).size == (256, 256)
    assert CV.eshop_icon("0100ABCD12340000", str(tmp_path), get=lambda u: 1 / 0) == got      # de la caché


def test_consola_en_info(tmp_path):
    """«CONSOLA: Switch 1» o «Switch 2» en el info.txt de SALIDA, por el kind de nx2-flow."""
    from nupstudio.core.nx2flow import console_name
    assert console_name(1) == console_name(4) == "Switch 1"
    assert console_name(2) == console_name(3) == "Switch 2" and console_name(None) == ""


def test_switch1_icon_frame(tmp_path, monkeypatch):
    """Juego de Switch 1: el icono que se ve en la consola lleva el marco (una sola vez)."""
    import io
    from PIL import Image
    from nupstudio.core import icons, pipeline
    from nupstudio.core.metaedit import AppMeta
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), (20, 120, 40)).save(buf, "JPEG")
    raw = buf.getvalue()
    framed = icons.frame_switch1(raw)
    im = Image.open(io.BytesIO(framed))
    assert im.size == (256, 256)
    assert im.getpixel((2, 2))[0] > 200                    # el borde rojo del marco
    assert abs(im.getpixel((128, 128))[1] - 120) < 12       # el centro, el icono
    assert icons.frame_switch1(framed) == framed            # ya lo lleva: no se pone dos veces
    assert icons.frame_switch1(None) is None
    assert icons.frame_switch1(raw, str(tmp_path / "no.png")) == raw
    app = AppMeta(title="x", icon=raw)
    monkeypatch.setattr(pipeline, "discover", lambda f: [])
    import nupstudio.core.nx2flow as N
    monkeypatch.setattr(N, "pkgs_kind", lambda pkgs, tid=0: 1)
    assert pipeline.console_icon(app, "x", "0100000000010000").icon == framed
    monkeypatch.setattr(N, "pkgs_kind", lambda pkgs, tid=0: 2)
    assert pipeline.console_icon(app, "x", "0100000000010000").icon == raw


def test_has_banner(tmp_path):
    """¿Tiene banner? El puesto a mano o el de la eShop ya bajado, sin ir a internet (para «Convertir»)."""
    from nupstudio.core import covers as CV
    site, cache, tid = str(tmp_path / "site"), str(tmp_path / "cache"), "0100AAAA00000000"
    assert not CV.has_banner(tid, cache, site) and not CV.has_banner("", cache, site)
    os.makedirs(os.path.join(cache, "covers"))
    open(os.path.join(cache, "covers", f"{tid}_banner.jpg"), "wb").write(b"\xff\xd8x")
    assert CV.has_banner(tid.lower(), cache, site)
    tid2 = "0100BBBB00000000"
    os.makedirs(os.path.dirname(CV.manual_path(site, tid2)))
    open(CV.manual_path(site, tid2), "wb").write(b"\xff\xd8x")
    assert CV.has_banner(tid2, None, site)


def test_keys_found_without_refresh(tmp_path):
    from nupstudio.core.nx1 import keys as K
    site = str(tmp_path)
    assert K.find(site) is None and not K.status(site)[0]
    sig0 = K.signature(site)
    os.makedirs(os.path.join(site, "KEYS"))
    with open(os.path.join(site, "KEYS", "Prod.keys.txt"), "w") as fh:       # Windows escondió el «.txt»
        fh.write("header_key = " + "11" * 32 + "\nkey_area_key_application_00 = " + "22" * 16 + "\n")
    assert K.signature(site) != sig0                                         # la pestaña lo ve sola
    assert K.status(site)[0] and K.load(site).header_key == b"\x11" * 32
