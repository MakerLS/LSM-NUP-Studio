"""NX2-Flow «preparado»: el romfs.map da, leído como lo lee el módulo de NX2-Flow, exactamente el mismo RomFS
que el romfs.bin de la carpeta NX2-FLOW normal."""
import os
import struct

import pytest

from nupstudio.core.metaedit import AppMeta
from nupstudio.core.pipeline import NX2PREP, publish_from_raw_folder

from test_core import TID, make_dump

TIDS = f"{TID:016X}"


def dump64(tmp_path):
    """El dump de prueba, de 64 bits (bit 0 de los flags del main.npdm)."""
    d = make_dump(tmp_path)
    for sub in ("base", os.path.join("updates", "65536")):
        p = os.path.join(d, sub, "exefs", "main.npdm")
        b = bytearray(open(p, "rb").read())
        b[0x0C] |= 1
        open(p, "wb").write(b)
    return d


def read_map(path: str, card_root: str) -> bytes:
    """La imagen RomFS entera, como la arma romfs.inc con el mapa (rutas de la SD -> carpeta card_root)."""
    import lz4.block
    m = open(path, "rb").read()
    assert m[:8] == b"NXR32MAP"
    ver, nst, image, nfiles, nblk = struct.unpack_from("<IIQII", m, 8)
    assert ver == 3
    at = 32
    files = []
    for _ in range(nfiles):
        files.append(m[at:at + 0x300].split(b"\0", 1)[0].decode())
        at += 0x300
    at += 64
    st = []
    for _ in range(nst):
        s_at, s_size = struct.unpack_from("<QQ", m, at)
        st.append((s_at, s_size, m[at + 40], m[at + 42]))
        at += 48
    blocks = []
    for _ in range(nblk):
        v, p, kept, kind = struct.unpack_from("<QQIB", m, at)
        blocks.append((v, p, kept, kind))
        at += 24
    assert len(m) == at + 8 * (-(-nst // 256)) + 8 * (-(-nblk // 256))
    data = {}

    def stream(pos, n):
        out = b""
        while n:
            s = next(x for x in st if x[0] <= pos < x[0] + x[1])
            f = files[s[2]]
            if f not in data:
                data[f] = open(os.path.join(card_root, *f.strip("/").split("/")), "rb").read()
            take = min(n, s[0] + s[1] - pos)
            out += data[f][pos - s[0]:pos - s[0] + take]
            pos += take
            n -= take
        return out
    img = bytearray()
    assert blocks == sorted(blocks, key=lambda b: b[0])
    for k, (v, p, kept, kind) in enumerate(blocks):
        n = (blocks[k + 1][0] if k + 1 < len(blocks) else image) - v
        assert v == len(img)
        if kind == 0:
            img += stream(p, n)
        elif kind == 1:
            img += bytes(n)
        else:
            assert kind == 3
            img += lz4.block.decompress(stream(p, kept), uncompressed_size=n)
    assert len(img) == image
    return bytes(img)


@pytest.mark.parametrize("fmt", [("raw", 0), ("lz4b", 0), ("spec", 19)])
def test_prepared_map_gives_the_same_romfs(tmp_path, fmt):
    """El generador, con un NUP de cada códec: el mismo RomFS que la carpeta NX2-Flow normal."""
    from nupstudio.core.archive import publish_nx2prep
    from nupstudio.core.parts import find_parts
    d = dump64(tmp_path)
    app = AppMeta(title="Mi Juego", publisher="Yo", display_version="v65536")
    site = str(tmp_path / "s")
    r = publish_from_raw_folder(d, app, TIDS, site, formats=[fmt], folders=[True])
    nup = (next(v for v in r.variants if v.key == "raw").published[0] if fmt[0] == "raw"
           else r.final_nups[0][1][0])
    publish_nx2prep([find_parts(nup)], TIDS, site, "Mi Juego", "Mi Juego", "Yo", "v65536", None, None)
    out = os.path.join(site, "SALIDA", f"[{TIDS}]")
    normal = os.path.join(out, f"[{TIDS}][FILES][NX2-FLOW]", "nx2-flow", "games", "Mi Juego")
    card = os.path.join(out, f"[{TIDS}][NUP][LZ4B][NX2-FLOW]")          # la raíz de la SD
    prep = os.path.join(card, "nx2-flow", "games", "Mi Juego")
    assert not os.path.exists(os.path.join(prep, "romfs.bin"))
    want = open(os.path.join(normal, "romfs.bin"), "rb").read()
    assert read_map(os.path.join(prep, "romfs.map"), card) == want
    for rel in ("info.txt", "exefs/main", "exefs/main.npdm", "exefs/rtld.stub",
                "aoc/0400123456789001/romfs.bin"):
        assert open(os.path.join(prep, rel), "rb").read() == open(os.path.join(normal, rel), "rb").read(), rel
    extra = os.path.getsize(os.path.join(prep, "romfs.extra"))
    if fmt[0] == "spec":                 # Zstandard: lo comprimido, otra vez en romfs.extra
        assert extra > 0x200
    else:                                # RAW / LZ4B: solo la cabecera y las tablas
        assert extra < 64 * 1024
    assert os.path.samefile(nup, os.path.join(prep, "game.nup"))          # enlazado: no ocupa más


def test_lz4b_prepared_from_the_tabs(tmp_path):
    """«LZ4B preparado»: el NUP LZ4B (aunque se pidiera otro) y la carpeta con ese mismo NUP dentro."""
    d = dump64(tmp_path)
    site = str(tmp_path / "s")
    r = publish_from_raw_folder(d, AppMeta(title="Mi Juego", display_version="v0"), TIDS, site,
                                formats=[("raw", 0)], folders=[True, NX2PREP], want_folder=False)
    out = os.path.join(site, "SALIDA", f"[{TIDS}]")
    tags = sorted(os.listdir(out))
    assert f"[{TIDS}][NUP][LZ4B]" in tags and f"[{TIDS}][NUP][LZ4B][NX2-FLOW]" in tags
    assert f"[{TIDS}][FILES][NX2-FLOW]" not in tags                       # (la carpeta, sin marcar)
    lz4 = dict(r.final_nups)["NUP][LZ4B"][0]
    prep = os.path.join(out, f"[{TIDS}][NUP][LZ4B][NX2-FLOW]", "nx2-flow", "games", "Mi Juego")
    assert os.path.samefile(lz4, os.path.join(prep, "game.nup"))
    from nupstudio.core.infofile import read_header
    assert "LZ4B NX2-Flow" in read_header(os.path.join(out, "info.txt"))["CONTENIDO_NUP"]


def _small_parts(monkeypatch, size):
    from nupstudio.core import archive, parts
    monkeypatch.setattr(parts, "FAT32_PART_SIZE", size)
    monkeypatch.setattr(archive, "FAT32_PART_SIZE", size)
    monkeypatch.setattr(archive, "needs_parts", lambda n: n > size)


def test_prepared_too_many_parts(tmp_path, monkeypatch):
    from nupstudio.core.nx2prep import PrepError
    _small_parts(monkeypatch, 20_000)
    with pytest.raises(PrepError):
        publish_from_raw_folder(dump64(tmp_path), AppMeta(title="J"), TIDS, str(tmp_path / "s"),
                                formats=[("raw", 0)], folders=[NX2PREP], fat32=True)


def test_prepared_fat32_parts(tmp_path, monkeypatch):
    _small_parts(monkeypatch, 120_000)
    d = dump64(tmp_path)
    site = str(tmp_path / "s")
    publish_from_raw_folder(d, AppMeta(title="Mi Juego", display_version="v0"), TIDS, site, formats=[("raw", 0)],
                            folders=[True, NX2PREP], fat32=True)
    out = os.path.join(site, "SALIDA", f"[{TIDS}]")
    card = os.path.join(out, f"[{TIDS}][NUP][LZ4B][NX2-FLOW]")
    prep = os.path.join(card, "nx2-flow", "games", "Mi Juego")
    assert os.path.isdir(os.path.join(prep, "game.nup")) and len(os.listdir(os.path.join(prep, "game.nup"))) > 1
    normal = os.path.join(out, f"[{TIDS}][FILES][NX2-FLOW]", "nx2-flow", "games", "Mi Juego")
    want = open(os.path.join(normal, "romfs.bin"), "rb").read()
    assert read_map(os.path.join(prep, "romfs.map"), card) == want


def test_prepared_refuses_32bit(tmp_path):
    from nupstudio.core.nx2prep import PrepError
    d = make_dump(tmp_path)                          # (flags 0: 32 bits)
    with pytest.raises(PrepError):
        publish_from_raw_folder(d, AppMeta(title="J"), TIDS, str(tmp_path / "s"), formats=[("raw", 0)],
                                folders=[NX2PREP])


def test_prepared_when_copying_to_the_sd(tmp_path):
    """Pasar a la SD para NX2-Flow: el NUP LZ4B, preparado en la SD (el mapa da el mismo RomFS); el ZSTD, tal cual."""
    import shutil
    from nupstudio.core import sdcopy, tosd
    d = dump64(tmp_path)
    site = str(tmp_path / "s")
    publish_from_raw_folder(d, AppMeta(title="Mi Juego", publisher="Yo", display_version="v65536"), TIDS, site,
                            formats=[("lz4b", 0), ("spec", 3)], folders=[True])
    out = os.path.join(site, "SALIDA", f"[{TIDS}]")
    assert not any("NX2-FLOW]" in t and "NUP" in t for t in os.listdir(out))          # SALIDA, a pelo
    g = tosd.scan_salida(site)[0]
    e = g.entry("nup_lz4b", tosd.NUP_TO_NX2)
    notes = []
    cs = sdcopy.game_copies(g, [e], tosd.FOR_NX2, "x", str(tmp_path / "gen"), notes=notes)
    assert not notes
    card = tmp_path / "card"
    for c in cs:                                                    # la SD, como la dejaría la copia
        dst = card / c.rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(c.src, dst)
    home = card / "nx2-flow" / "games" / "Mi Juego"
    assert (home / "game.nup").stat().st_size == os.path.getsize(g.entry("nup_lz4b", tosd.NUP_TO_NL).src)
    assert [c.rel for c in cs].index("nx2-flow/games/Mi Juego/info.txt") > \
        [c.rel for c in cs].index("nx2-flow/games/Mi Juego/romfs.map")                  # info.txt, al final
    normal = os.path.join(out, f"[{TIDS}][FILES][NX2-FLOW]", "nx2-flow", "games", "Mi Juego", "romfs.bin")
    assert read_map(str(home / "romfs.map"), str(card)) == open(normal, "rb").read()
    assert (card / "nx2-flow" / "covers" / f"{TIDS}.jpg").is_file()
    cs = sdcopy.game_copies(g, [g.entry("nup_zmed", tosd.NUP_TO_NX2)], tosd.FOR_NX2, "x", str(tmp_path / "gen"))
    rels = [c.rel for c in cs]
    assert any(r.startswith("nx2-flow/games/") and r.endswith("[ZSTD].nup") for r in rels)   # tal cual
    assert not any(r.endswith("romfs.map") for r in rels)
