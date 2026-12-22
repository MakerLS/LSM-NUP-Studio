"""Pasar a la SD: lo que hay en SALIDA, dónde está la SD y lo que se hace para cada lanzador."""
import json
import os

from nupstudio.core import tosd

TID = "0100AAAA00000000"


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _salida(site, nl=True, nx2=True, nup=True, raw=True):
    g = os.path.join(site, "SALIDA", f"[{TID}]")
    _w(os.path.join(g, "info.txt"), f"TITLE_ID: {TID}\nNOMBRE: Juego de prueba\n---\n".encode())
    _w(os.path.join(g, "icon.jpg"))
    if nl:
        home = os.path.join(g, f"[{TID}][FILES][N-LAUNCHER]", "switch", "n-launcher", TID.lower(), "game")
        _w(os.path.join(home, "info.txt"), b"title=Juego NL\n")
        _w(os.path.join(home, "romfs.bin"), b"r" * 100)
    if nx2:
        _w(os.path.join(g, f"[{TID}][FILES][NX2-FLOW]", "nx2-flow", "games", "Juego", "info.txt"), b"title=J\n")
        _w(os.path.join(g, f"[{TID}][FILES][NX2-FLOW]", "nx2-flow", "games", "Juego", "icon.jpg"), b"limpio")
    if nup:
        _w(os.path.join(g, f"[{TID}][NUP][RAW]", "nx2-flow", "games", "Juego [v0] [RAW].nup"), b"n" * 50)
        _w(os.path.join(g, f"[{TID}][NUP][RAW]", "nx2-flow", "covers", f"{TID}.jpg"))
    if raw:
        _w(os.path.join(g, f"[{TID}][FILES][RAW]", "Juego", "base", "romfs", "a.bin"), b"a" * 7)
    return g


def test_all_formats(tmp_path):
    _salida(str(tmp_path))
    games = tosd.scan_salida(str(tmp_path))
    assert len(games) == 1
    g = games[0]
    assert g.tid == TID and g.title == "Juego de prueba" and g.icon
    assert [k for k, *_x in tosd.FORMATS if g.has(k)] == ["nup_raw", tosd.DIR_NL, tosd.DIR_NX2, tosd.DIR_RAW]
    nl = g.entry("nup_raw", tosd.NUP_TO_NL)
    nx = g.entry("nup_raw", tosd.NUP_TO_NX2)
    assert nx.root and nx.src.endswith("[NUP][RAW]")                     # (con sus carátulas)
    assert not nl.root and nl.src.endswith(".nup") and nl.size == 50 and nl.label == "RAW"
    assert nl.dest == tosd.NL_GAMES_DEFAULT
    assert g.formats[tosd.DIR_NL][0].root and g.formats[tosd.DIR_NL][0].size > 100
    assert tosd.default_marks(g) == {tosd.DIR_NL}
    assert tosd.default_marks(g, tosd.FOR_NX2) == {tosd.DIR_NX2}               # (sin NUP LZ4B: su carpeta)
    assert tosd.EXCLUSIVE == [set(tosd.NUP_KEYS) | {tosd.DIR_NL, tosd.DIR_NX2, tosd.DIR_RAW}] and len(tosd.NUP_KEYS) == 5
    raw = g.formats[tosd.DIR_RAW][0]
    for launcher, where in ((tosd.FOR_NL, "juegos/Juego/base/romfs/a.bin"), (tosd.FOR_NX2, "nx2-flow/games/Juego/base/romfs/a.bin")):
        cs = sdcopy.game_copies(g, [raw], launcher, "juegos", str(tmp_path / "gen"), covers=False)
        assert [c.rel for c in cs] == [where]


def test_only_what_exists(tmp_path):
    _salida(str(tmp_path), nl=False, nx2=False)
    g = tosd.scan_salida(str(tmp_path))[0]
    assert g.has("nup_raw") and not g.has("nup_lz4b")
    assert not g.has(tosd.DIR_NL) and not g.has(tosd.DIR_NX2) and g.has(tosd.DIR_RAW)
    assert tosd.default_marks(g) == set()


def test_nothing_for_the_console(tmp_path):
    _salida(str(tmp_path), nl=False, nx2=False, nup=False, raw=False)
    assert tosd.scan_salida(str(tmp_path)) == []
    assert tosd.scan_salida(str(tmp_path / "nada")) == []


def test_nup_in_parts(tmp_path):
    games = tmp_path / "SALIDA" / f"[{TID}]" / f"[{TID}][NUP][ZSTD][MED]" / "nx2-flow" / "games"
    _w(str(games / "Juego.nup.001"), b"a" * 10)
    _w(str(games / "Juego.nup.002"), b"b" * 5)
    g = tosd.scan_salida(str(tmp_path))[0]
    e = g.entry("nup_zmed", tosd.NUP_TO_NL)
    assert e.size == 15 and e.label == "ZSTD MED"
    assert g.title == "Juego"


def test_switch_sd_and_nl_games_dir(tmp_path):
    sd = tmp_path / "sd"
    sd.mkdir()
    assert not tosd.looks_like_switch_sd(str(sd))
    (sd / "Nintendo").mkdir()
    assert tosd.looks_like_switch_sd(str(sd))
    assert tosd.nl_games_dir(str(sd)) == tosd.NL_GAMES_DEFAULT
    _w(str(sd / "switch" / "n-launcher" / "menu.cfg"), b"lang=es\ngames=sdmc:/juegos/nl/\n")
    assert tosd.nl_games_dir(str(sd)) == "juegos/nl"
    _w(str(sd / "switch" / "n-launcher" / "menu.cfg"), b"games=/../x\n")
    assert tosd.nl_games_dir(str(sd)) == tosd.NL_GAMES_DEFAULT


def test_parse_mtp():
    devs = [
        {"name": "Nintendo Switch 2", "path": r"::{x}\\?\usb#vid_057e&pid_201d#otro#{6ac2}",
         "storages": {"name": "SD Card", "path": "A", "free": "100", "total": "200"}},
        {"name": "Nintendo Switch 2", "path": r"::{x}\\?\usb#vid_057e&pid_201d#lsm-nup-mtp#{6ac2}",
         "storages": [{"name": "SD Card", "path": "B", "free": 5, "total": None}, {"name": "Saves", "path": "C"}]},
    ]
    ts = tosd.parse_mtp(json.dumps(devs))
    assert [t.path for t in ts] == ["B", "A"]
    assert ts[0].ours and ts[0].free == 5 and ts[0].total is None and "NUP Uplink" in ts[0].name
    assert ts[1].free == 100 and not ts[1].ours
    assert tosd.parse_mtp("") == [] and tosd.parse_mtp("basura") == []


# ---------------------------------------------------------------- pasar a la SD (tarjeta en un lector)
from nupstudio.core import sdcopy  # noqa: E402


def _card(tmp_path, fs="exFAT"):
    sd = tmp_path / "sd"
    (sd / "Nintendo").mkdir(parents=True, exist_ok=True)
    return tosd.Target("card", "E:", str(sd), fs, 10 ** 12, 10 ** 12), sd


def test_sd_name():
    assert sdcopy.sd_name("Pokémon™: Leyendas ¿Z-A?") == "PokemonTM_ Leyendas _Z-A_"
    assert sdcopy.sd_rel("nx2-flow\\games", "Ñandú.nup") == "nx2-flow/games/Nandu.nup"


def test_copy_to_card(tmp_path):
    _salida(str(tmp_path))
    g = tosd.scan_salida(str(tmp_path))[0]
    t, sd = _card(tmp_path)
    _w(str(sd / "switch" / "n-launcher" / "menu.cfg"), b"games=/juegos\n")
    sel = [(g, [g.formats[tosd.DIR_NL][0], g.entry("nup_raw", tosd.NUP_TO_NL)])]
    plan = sdcopy.prepare(t, sel, str(tmp_path / "stg"))
    rels = [c.rel for c in plan.copies]
    home = f"switch/n-launcher/{TID.lower()}/game"
    assert f"{home}/romfs.bin" in rels and "juegos/Juego [v0] [RAW].nup" in rels
    assert rels.index(f"{home}/info.txt") > rels.index(f"{home}/romfs.bin")     # info.txt, al final
    assert plan.games == 1 and plan.fits and not plan.replace and plan.already == 0
    seen = []
    sdcopy.execute(plan, str(tmp_path / "stg"), progress=seen.append)
    assert (sd / home / "romfs.bin").read_bytes() == b"r" * 100
    assert (sd / "juegos" / "Juego [v0] [RAW].nup").stat().st_size == 50
    assert seen[-1][0] == seen[-1][1] and seen[-1][3] == sdcopy.PHASE
    assert not list(sd.rglob("*" + sdcopy.PART_SUFFIX))
    # otra vez: todo está ya (mismo tamaño) -> nada que copiar; con otro tamaño, se reemplaza
    assert not sdcopy.prepare(t, sel, str(tmp_path / "stg")).copies
    (sd / home / "romfs.bin").write_bytes(b"viejo")
    plan = sdcopy.prepare(t, sel, str(tmp_path / "stg"))
    assert plan.replace == [f"{home}/romfs.bin"] and plan.need == 95


def test_game_in_donor_is_left_alone(tmp_path):
    _salida(str(tmp_path))
    g = tosd.scan_salida(str(tmp_path))[0]
    t, sd = _card(tmp_path)
    home = f"sdmc:/switch/n-launcher/{TID.lower()}/game"
    _w(str(sd / "nx2-flow" / ".layered"), f"nx2-flow layered 1\nhome\t{home}\nfolder\t0100bfe00e9ca000\n".encode())
    plan = sdcopy.prepare(t, [(g, [g.formats[tosd.DIR_NL][0]])], str(tmp_path / "stg"))
    assert plan.in_donor == ["Juego de prueba"] and not plan.copies
    plan = sdcopy.prepare(t, [(g, [g.formats[tosd.DIR_NX2][0]])], str(tmp_path / "stg"))   # otro: sí
    assert plan.copies and not plan.in_donor


def test_fat32_and_space(tmp_path, monkeypatch):
    _salida(str(tmp_path))
    g = tosd.scan_salida(str(tmp_path))[0]
    t, _sd = _card(tmp_path, "FAT32")
    monkeypatch.setattr(sdcopy, "FAT32_MAX", 60)
    plan = sdcopy.prepare(t, [(g, [g.formats[tosd.DIR_NL][0]])], str(tmp_path / "stg"))
    assert plan.too_big and plan.too_big[0].endswith("romfs.bin")
    t.free = 5
    assert not sdcopy.prepare(t, [(g, [g.formats[tosd.DIR_NX2][0]])], str(tmp_path / "stg")).fits


# ---------------------------------------------------------------- lo que se hace para cada lanzador
def _icon(color=(200, 30, 60)) -> bytes:
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (256, 256), color).save(b, "JPEG")
    return b.getvalue()


def test_n_launcher_as_it_is_and_no_covers(tmp_path):
    _salida(str(tmp_path))
    g = tosd.scan_salida(str(tmp_path))[0]
    sel = [g.formats[tosd.DIR_NL][0], g.entry("nup_raw", tosd.NUP_TO_NL)]
    cs = sdcopy.game_copies(g, sel, tosd.FOR_NL, "juegos", str(tmp_path / "gen"))
    by = {c.rel: c for c in cs}
    assert "juegos/Juego [v0] [RAW].nup" in by and f"switch/n-launcher/{TID.lower()}/game/romfs.bin" in by
    assert all(not c.src.startswith(str(tmp_path / "gen")) for c in cs)                  # todo, tal cual de SALIDA
    assert not any(r.startswith("nx2-flow/covers") for r in by)                          # N Launcher: sin carátulas


def test_nx2flow_covers(tmp_path):
    from PIL import Image
    import io
    _salida(str(tmp_path))
    g0 = os.path.join(str(tmp_path), "SALIDA", f"[{TID}]")
    _w(os.path.join(g0, "icon.jpg"), _icon())
    _w(os.path.join(g0, "info.txt"), f"TITLE_ID: {TID}\nNOMBRE: Juego de prueba\nCONSOLA: Switch 1\n"
                                     f"EDITOR: Yo\n---\n".encode())
    g = tosd.scan_salida(str(tmp_path))[0]
    cs = sdcopy.game_copies(g, [g.formats[tosd.DIR_NX2][0]], tosd.FOR_NX2, "juegos", str(tmp_path / "gen"))
    by = {c.rel: c for c in cs}
    assert by["nx2-flow/games/Juego/icon.jpg"].src.startswith(g0)                         # el icono, tal cual
    assert f"nx2-flow/covers/{TID}.jpg" in by and f"nx2-flow/covers/full/{TID}.jpg" in by
    Image.open(io.BytesIO(open(by[f"nx2-flow/covers/{TID}.jpg"].src, "rb").read())).verify()
    cs = sdcopy.game_copies(g, [g.formats[tosd.DIR_NX2][0]], tosd.FOR_NX2, "juegos", str(tmp_path / "gen"),
                            covers=False)
    assert not any(c.rel.startswith("nx2-flow/covers") for c in cs)


def test_masks_folder(tmp_path, monkeypatch):
    """El marco del icono sale de MASCARAS (se pone ahí el de fábrica si falta) y se puede cambiar."""
    from PIL import Image
    import io
    from nupstudio.core import icons, masks
    monkeypatch.setenv("NUPSTUDIO_MASKS_DIR", str(tmp_path / "MASCARAS"))
    a = icons.frame_switch1(_icon((10, 10, 200)))
    assert (tmp_path / "MASCARAS" / masks.ICON_MASK).is_file()                          # el de fábrica, ahí
    Image.new("RGBA", (256, 256), (0, 255, 0, 255)).save(tmp_path / "MASCARAS" / masks.ICON_MASK)  # otro marco
    b = Image.open(io.BytesIO(icons.frame_switch1(_icon((10, 10, 200))))).convert("RGB").getpixel((128, 128))
    assert a != icons.frame_switch1(_icon((10, 10, 200))) and b[1] > 200 and b[2] < 60
