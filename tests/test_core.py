"""Pruebas del núcleo con dumps sintéticos (sin datos de juegos reales)."""
from __future__ import annotations

import filecmp
import os
import random
import struct

import pytest

from nupstudio.core import format as F
from nupstudio.core.ops import extract, plan_extract, verify
from nupstudio.core.parts import find_parts, split_file
from nupstudio.core.policy import ALL_POLICIES, PROFILES
from nupstudio.core.reader import NupError, NupReader
from nupstudio.core.sources import auto_metadata, build_inputs, discover, inputs_from_nup
from nupstudio.core.writer import write_nup

TID = 0x0400123456789000


def _npdm(tid: int) -> bytes:
    return b"META" + b"\0" * 0x7C + b"ACI0" + b"\0" * 12 + struct.pack("<Q", tid) + b"\0" * 32


def _nso(body: int = 4096) -> bytes:
    h = bytearray(0x100)
    h[0:4] = b"NSO0"
    struct.pack_into("<III", h, 0x10, 0x100, 0, body)  # text: file_off, mem_off, size
    h[0x40:0x60] = bytes(range(32))                    # build id
    return bytes(h) + os.urandom(body)


def _write(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(data)


@pytest.fixture
def dump(tmp_path):
    return make_dump(tmp_path)


def make_dump(tmp_path):
    d = tmp_path / "Mi Juego"
    rnd = random.Random(1)
    text = ("hola mundo " * 50000).encode()
    _write(d / "base/exefs/main", _nso())
    _write(d / "base/exefs/main.npdm", _npdm(TID))
    _write(d / "base/romfs/data/texto.txt", text)
    _write(d / "base/romfs/data/ruido.bin", rnd.randbytes(300_000))
    _write(d / "base/romfs/data/copia.txt", text)          # duplicado -> dedup
    _write(d / "base/romfs/vacio.bin", b"")
    _write(d / "base/romfs/.listing", b"artefacto")
    _write(d / "base/romfs/ñandú/π.dat", bytes(200_000))
    _write(d / "updates/65536/exefs/main", _nso())
    _write(d / "updates/65536/exefs/main.npdm", _npdm(TID))
    _write(d / "updates/65536/romfs/data/texto.txt", text + b"v2")
    _write(d / "dlc/0400123456789001/0/romfs/dlc.bin", text[:150_000])
    _write(d / "icon.png", _png())
    return str(d)


def _png() -> bytes:
    from PIL import Image
    import io
    b = io.BytesIO()
    Image.new("RGBA", (512, 300), (200, 30, 60, 255)).save(b, "PNG")
    return b.getvalue()


def _pack(dump, out, profile):
    pkgs = discover(dump)
    am = auto_metadata(dump)
    from nupstudio.core.icons import normalize_icon
    meta = F.Meta(title=am.title, publisher="Yo", display_version="1.0.1",
                  icon=normalize_icon(open(am.icon_path, "rb").read()), titles={"es": "Mi Juego"})
    return write_nup(out, build_inputs(pkgs, meta), ALL_POLICIES[profile])


@pytest.mark.parametrize("profile", list(ALL_POLICIES))
def test_roundtrip(dump, tmp_path, profile):
    out = str(tmp_path / f"{profile}.nup")
    res = _pack(dump, out, profile)
    assert res.dedup >= 1
    with NupReader(out) as r:
        assert [p.rec.kind for p in r.packages] == [0, 1, 2]
        assert r.packages[0].rec.title_id == TID
        assert r.packages[2].rec.title_id == 0x0400123456789001
        m = r.packages[0].meta
        assert m.title == "Mi Juego" and m.titles["es"] == "Mi Juego"
        assert m.icon[:2] == b"\xff\xd8" and m.build_id == bytes(range(32))
        names = {n for n, _ in r.walk(r.packages[0].rec.root_dir)}
        assert "romfs/.listing" not in names and "romfs/ñandú/π.dat" in names
        assert verify(r) == []
        ex = tmp_path / f"ex_{profile}"
        extract(r, str(ex), plan_extract(r))
    for rel in ["base/romfs/data/texto.txt", "base/romfs/data/ruido.bin",
                "updates/65536/romfs/data/texto.txt", "dlc/0400123456789001/0/romfs/dlc.bin",
                "base/romfs/ñandú/π.dat", "base/exefs/main"]:
        assert filecmp.cmp(os.path.join(dump, rel), ex / rel, shallow=False), rel


def test_codecs_by_profile(dump, tmp_path):
    out = str(tmp_path / "c.nup")
    _pack(dump, out, "lz4b")
    with NupReader(out) as r:
        ex = r.dir_file_set(r.packages[0].rec.exefs_dir)
        for i, fr in enumerate(r.files):
            if i in ex:
                assert fr.codec == F.Codec.RAW
        assert any(fr.codec == F.Codec.LZ4B for fr in r.files)


def test_recompress_and_parts(dump, tmp_path):
    a = str(tmp_path / "a.nup")
    _pack(dump, a, "spec")
    b = str(tmp_path / "b.nup")
    with NupReader(a) as r:
        write_nup(b, inputs_from_nup(r), ALL_POLICIES["lz4b"])
    with NupReader(b) as r:
        assert verify(r) == [] and r.packages[0].meta.title == "Mi Juego"
    parts = split_file(b, part_size=100_000)
    os.remove(b)
    assert len(parts) > 2 and find_parts(parts[1]) == parts
    with NupReader(parts[0]) as r:
        assert verify(r) == []


def test_corruption_detected(dump, tmp_path):
    out = str(tmp_path / "x.nup")
    _pack(dump, out, "raw")
    with NupReader(out) as r:
        fr = max(r.files, key=lambda f: f.size)
        off = fr.extent_offset + 10
    with open(out, "r+b") as fh:
        fh.seek(off)
        b = fh.read(1)
        fh.seek(off)
        fh.write(bytes([b[0] ^ 0xFF]))
    with NupReader(out) as r:
        assert verify(r)
    with open(out, "r+b") as fh:
        fh.seek(0x90)
        fh.write(b"\xAA")
    with pytest.raises(NupError):
        NupReader(out)


def test_naming():
    from types import SimpleNamespace as N
    from nupstudio.core.naming import auto_version, default_publisher, nup_filename
    B, U, D = F.Kind.BASE, F.Kind.UPDATE, F.Kind.ADDON
    assert auto_version([N(kind=B, version=0)]) == "v0"
    assert auto_version([N(kind=B, version=0), N(kind=U, version=65536), N(kind=U, version=131072)]) == "v131072"
    assert auto_version([N(kind=B, version=0), N(kind=D, version=0)]) == "v0 + DLCs"
    assert auto_version([N(kind=B, version=0), N(kind=U, version=65536), N(kind=D, version=0)]) == "v65536 + DLCs"
    assert nup_filename("Mario Kart World", "v65536 + DLCs") == "Mario Kart World [v65536 + DLCs].nup"
    assert nup_filename('Zelda: "TotK"?', "v0") == "Zelda - TotK [v0].nup"
    assert default_publisher() == "LSM NUP Studio"
    from nupstudio.core.naming import retag
    assert nup_filename("Mario Kart World", "v65536 + DLCs", "raw") == "Mario Kart World [v65536 + DLCs] [RAW].nup"
    assert nup_filename("X", "v0", "spec") == "X [v0] [ZSTD].nup"
    assert retag("/d/X [v0] [ZSTD].nup", "raw") == "/d/X [v0] [RAW].nup"
    assert retag("/d/X [v0].nup", "lz4b") == "/d/X [v0] [LZ4B].nup"
    assert retag("/d/X [v0] [RAW].nup.001", "spec") == "/d/X [v0] [ZSTD].nup"
    from nupstudio.core.naming import tag_from_counts
    assert tag_from_counts({0: 5, 1: 0, 2: 0}) == "raw"
    assert tag_from_counts({0: 5, 1: 2, 2: 0}) == "spec"
    assert tag_from_counts({0: 5, 1: 2, 2: 1}) == "lz4b"


def test_name_follows_real_content(tmp_path):
    """Perfil Zstd pero nada se puede comprimir -> el archivo acaba en [RAW]."""
    from nupstudio.core.naming import finalize_name
    d = tmp_path / "d"
    # todo aleatorio (incomprimible), incluido el npdm
    _write(d / "base/exefs/main", os.urandom(5000))
    _write(d / "base/exefs/main.npdm", b"META" + os.urandom(0x7C) + b"ACI0" + os.urandom(12)
           + struct.pack("<Q", TID) + os.urandom(32))
    _write(d / "base/romfs/ruido.bin", os.urandom(200_000))
    out = tmp_path / "Juego [v0] [ZSTD].nup"
    res = write_nup(str(out), build_inputs(discover(str(d)), F.Meta()), PROFILES["spec"])
    finalize_name(res)
    assert res.path.endswith("Juego [v0] [RAW].nup") and os.path.exists(res.path) and not out.exists()
