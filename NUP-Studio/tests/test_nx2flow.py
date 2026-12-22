"""Carpeta para nx2-flow: romfs.bin (imagen RomFS de nx2-flow), exefs + stubs, info.txt, nombre."""
import os
import random
import struct

import pytest

from nupstudio.core import nx2flow as X
from nupstudio.core import format as F


def _name_hash(parent, name):
    h = (parent ^ 123456789) & 0xFFFFFFFF
    for b in name:
        h = ((h >> 5) | (h << 27)) & 0xFFFFFFFF
        h ^= b
    return h


class RomFS:
    """Lector independiente: busca por las tablas hash, como la consola (no recorre en orden)."""
    def __init__(self, data: bytes):
        self.d = data
        hs, = struct.unpack_from("<Q", data, 0)
        assert hs == 0x50
        v = struct.unpack_from("<QQQQQQQQQ", data, 8)
        self.dh = (v[0], v[1]); self.dt = (v[2], v[3]); self.fh = (v[4], v[5]); self.ft = (v[6], v[7])
        self.data_at = v[8]
        assert self.data_at == 0x200

    def _dir_entry(self, off):
        p, sib, child, file, nxt, nl = struct.unpack_from("<IIIIII", self.d, self.dt[0] + off)
        name = self.d[self.dt[0] + off + 0x18:self.dt[0] + off + 0x18 + nl]
        return p, sib, child, file, nxt, name

    def _file_entry(self, off):
        p, sib, fo, fs, nxt, nl = struct.unpack_from("<IIQQII", self.d, self.ft[0] + off)
        name = self.d[self.ft[0] + off + 0x20:self.ft[0] + off + 0x20 + nl]
        return p, sib, fo, fs, nxt, name

    def _lookup(self, table, entry, parent, name):
        n = table[1] // 4
        h = _name_hash(parent, name) % n
        off, = struct.unpack_from("<I", self.d, table[0] + 4 * h)
        while off != 0xFFFFFFFF:
            e = entry(off)
            if e[0] == parent and e[5] == name:
                return off, e
            off = e[4]
        return None, None

    def read(self, path: str) -> bytes:
        parts = path.encode().split(b"/")
        parent = 0
        for p in parts[:-1]:
            parent, e = self._lookup(self.dh, self._dir_entry, parent, p)
            assert parent is not None, f"carpeta no encontrada: {p}"
        off, e = self._lookup(self.fh, self._file_entry, parent, parts[-1])
        assert off is not None, f"archivo no encontrado: {path}"
        fo, fs = e[2], e[3]
        assert fo % 16 == 0
        return self.d[self.data_at + fo:self.data_at + fo + fs]

    def walk(self, off=0, prefix=""):
        """Recorrido por hijos/hermanos: lista todo lo que hay (para ver que no sobra nada)."""
        p, sib, child, file, nxt, name = self._dir_entry(off)
        out = []
        f = file
        while f != 0xFFFFFFFF:
            e = self._file_entry(f)
            out.append(prefix + e[5].decode())
            f = e[1]
        c = child
        while c != 0xFFFFFFFF:
            ce = self._dir_entry(c)
            out += self.walk(c, prefix + ce[5].decode() + "/")
            c = ce[1]
        return out


def _tree(tmp_path, spec: dict[str, bytes]):
    for rel, data in spec.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


@pytest.mark.parametrize("n", [0, 1, 2, 5, 40, 300])
def test_romfs_roundtrip(tmp_path, n):
    rnd = random.Random(n)
    names = ["a", "b", "Data", "sound", "ñandú", "日本語", "x" * 70]
    spec = {}
    for i in range(n):
        depth = rnd.randint(0, 3)
        path = "/".join(rnd.choice(names) + str(rnd.randint(0, 3)) for _ in range(depth))
        path = (path + "/" if path else "") + f"f{i}_{rnd.choice(names)}.bin"
        spec[path] = os.urandom(rnd.choice([0, 1, 15, 16, 17, 1000, 70000]))
    _tree(tmp_path / "romfs", spec)
    files = {k: (len(v), str(tmp_path / "romfs" / k)) for k, v in spec.items()}
    out = tmp_path / "romfs.bin"
    total = X.write_romfs(str(out), files)
    data = out.read_bytes()
    assert len(data) == total
    r = RomFS(data)
    for k, v in spec.items():
        assert r.read(k) == v                                    # se encuentra por hash y su contenido es exacto
    assert sorted(r.walk()) == sorted(spec)                      # y no hay nada más


def test_romfs_file_folder_clash(tmp_path):
    with pytest.raises(X.LayoutError):
        X.romfs_layout({"a": (1, None), "a/b": (1, None)})


def test_folder_name_for():
    assert X.folder_name_for("Pokémon Legends: Z-A", "x") == "Pokemon Legends - Z-A"
    assert X.folder_name_for("  ..Zelda?  ", "x") == "Zelda"
    assert X.folder_name_for("日本語", "0400") == "0400"
    assert len(X.folder_name_for("a" * 200, "x")) == 80


def _nso(word: int, compressed: bool) -> bytes:
    b = bytearray(0x100)
    b[:4] = b"NSO0"
    if compressed:
        payload = bytes([0x40]) + struct.pack("<I", word) + b"\0" * 8     # token: 4 literales
        struct.pack_into("<I", b, 0x0C, 1)
    else:
        payload = struct.pack("<I", word) + b"\0" * 8
    struct.pack_into("<I", b, 0x10, 0x100)
    struct.pack_into("<I", b, 0x60, len(payload))
    return bytes(b) + payload


def test_kind_and_info():
    npdm = bytearray(0x200)
    npdm[:4] = b"META"
    npdm[0x0C] = 1                                   # 64 bits
    struct.pack_into("<I", npdm, 0x70, 0x100)
    npdm[0x100:0x104] = b"ACI0"
    struct.pack_into("<Q", npdm, 0x110, 0x0400D1D02399A000)
    assert X.first_word(_nso(1, False)) == 1 and X.first_word(_nso(1, True)) == 1
    assert X.game_kind(_nso(1, True), bytes(npdm), 0)[:2] == (2, 0x0400D1D02399A000)       # nativo Switch 2
    assert X.game_kind(_nso(1, True), bytes(npdm), 0x0100000000010000)[0] == 3              # Switch 2 Edition
    s1 = bytearray(npdm)
    struct.pack_into("<Q", s1, 0x110, 0x0100000000010000)
    assert X.game_kind(_nso(0xD503201F, False), bytes(s1), 0x0100000000010000)[0] == 1      # Switch
    assert X.game_kind(_nso(1, True), bytes(s1), 0x0100000000010000)[0] == 1                # Switch con ZBIC (#63)
    assert X.classify_kind(False, 1, 0x0100000000010000, 0) == 3                            # sin id: la palabra
    nacp = bytearray(0x4000)
    struct.pack_into("<QQ", nacp, 0x3080, 123, 456)
    t = X.info_txt(0x0400D1D02399A000, 2, "Juego: X", "NUP Studio", "v0", bytes(nacp))
    assert "title_id=0400d1d02399a000\nkind=2\ntitle=Juego: X\n" in t and "save=123\njournal=456\n" in t


def test_build_folder_layers(tmp_path):
    """Base + 2 updates + DLC: exefs de la update más alta, romfs con capas, DLC en aoc/<id>/, stubs, info.txt."""
    from types import SimpleNamespace as P
    _tree(tmp_path, {
        "base/exefs/main": _nso(1, True), "base/exefs/sdk": b"SDK-BASE", "base/exefs/subsdk0": b"S0",
        "base/romfs/a.txt": b"base-a", "base/romfs/d/b.txt": b"base-b",
        "u1/exefs/main": _nso(1, True) + b"u1", "u1/exefs/sdk": b"SDK-U1", "u1/romfs/a.txt": b"u1-a",
        "u2/exefs/main": _nso(1, True) + b"u2", "u2/exefs/sdk": b"SDK-U2", "u2/romfs/d/c.txt": b"u2-c",
        "dlc/romfs/dlc.txt": b"DLC",
    })
    pkgs = [P(kind=F.Kind.UPDATE, version=131072, path=str(tmp_path / "u2")),
            P(kind=F.Kind.BASE, version=0, path=str(tmp_path / "base")),
            P(kind=F.Kind.ADDON, version=0, path=str(tmp_path / "dlc"), title_id=0x0400123456789001),
            P(kind=F.Kind.UPDATE, version=65536, path=str(tmp_path / "u1"))]
    dest = tmp_path / "out" / "Juego"
    X.build_folder(str(dest), pkgs, 0x0400123456789000, "Juego", "LSM", "v131072 + DLCs", b"ICON", None)
    ex = sorted(os.listdir(dest / "exefs"))
    assert "main" in ex and "sdk" in ex and "subsdk0" not in ex          # módulos de la update más alta (u2)
    assert (dest / "exefs" / "main").read_bytes().endswith(b"u2") and (dest / "exefs" / "sdk").read_bytes() == b"SDK-U2"
    assert "subsdk0.stub" in ex and "rtld.stub" in ex and "main.stub" not in ex
    r = RomFS((dest / "romfs.bin").read_bytes())
    assert r.read("a.txt") == b"u1-a" and r.read("d/b.txt") == b"base-b" and r.read("d/c.txt") == b"u2-c"
    assert sorted(r.walk()) == ["a.txt", "d/b.txt", "d/c.txt"]                # el DLC va aparte
    assert os.listdir(dest / "aoc") == ["0400123456789001"]
    assert RomFS((dest / "aoc" / "0400123456789001" / "romfs.bin").read_bytes()).read("dlc.txt") == b"DLC"
    info = (dest / "info.txt").read_text()
    assert "title_id=0400123456789000\nkind=2\ntitle=Juego\n" in info
    assert (dest / "icon.jpg").read_bytes() == b"ICON"


def test_carpeta_n_launcher(tmp_path):
    """switch/n-launcher/<titleid>/game como lo deja N Launcher: exefs (+ .stub), romfs.bin, info.txt (su formato,
    el último), icon.jpg; los DLC en aoc/<índice>/00… + .ok. kind como él: 04… -> 2, si no 1, y 4 si es de 32 bits."""
    from types import SimpleNamespace as P
    npdm = bytearray(0x200)
    npdm[0:4] = b"META"
    npdm[0x0C] = 0x07                                   # 64 bits, aspace 3
    struct.pack_into("<I", npdm, 0x14, 32 << 20)        # system resource: 32 MB
    struct.pack_into("<I", npdm, 0x70, 0x100)
    npdm[0x100:0x104] = b"ACI0"
    sac = bytes([0x01]) + b"bt" + bytes([0x04]) + b"btm:u" + bytes([0x02]) + b"fsp"
    struct.pack_into("<II", npdm, 0x128, 0x40, len(sac))
    npdm[0x140:0x140 + len(sac)] = sac
    _tree(tmp_path, {"base/exefs/main": _nso(1, True), "base/exefs/main.npdm": bytes(npdm),
                     "base/romfs/a.txt": b"base-a", "dlc/romfs/dlc.txt": b"DLC"})
    pkgs = [P(kind=F.Kind.BASE, version=0, path=str(tmp_path / "base")),
            P(kind=F.Kind.ADDON, version=0, path=str(tmp_path / "dlc"), title_id=0x0100123456789001)]
    nacp = bytearray(0x4000)
    struct.pack_into("<QQ", nacp, 0x3080, 123, 456)
    game = tmp_path / "n" / "game"
    X.build_nlauncher(str(game), pkgs, 0x0100123456789000, "Juego S1", "NUP Studio", "v0", b"ICON", bytes(nacp))
    assert sorted(os.listdir(game)) == ["exefs", "icon.jpg", "info.txt", "romfs.bin"]
    aoc = tmp_path / "n" / "aoc" / "0001"
    assert sorted(os.listdir(aoc)) == [".ok", "00"]                             # en partes aunque sea pequeño
    assert RomFS((aoc / "00").read_bytes()).read("dlc.txt") == b"DLC"
    assert (aoc / ".ok").read_text() == f"nca=nup-studio-0100123456789001\nsize={(aoc / '00').stat().st_size}\n"
    # de Convertir (Switch 1): el nombre real del NCA del DLC, para que N Launcher lo dé por extraído
    (tmp_path / ".dlc_nca.txt").write_text("0100123456789001=0123456789abcdef0123456789abcdef.nca\n")
    game2 = tmp_path / "n2" / "game"
    X.build_nlauncher(str(game2), pkgs, 0x0100123456789000, "Juego S1", "NUP Studio", "v0", None, bytes(nacp))
    assert (tmp_path / "n2" / "aoc" / "0001" / ".ok").read_text().startswith(
        "nca=0123456789abcdef0123456789abcdef.nca\n")
    assert "rtld.stub" in os.listdir(game / "exefs") and "main" in os.listdir(game / "exefs")
    assert RomFS((game / "romfs.bin").read_bytes()).read("a.txt") == b"base-a"
    assert (game / "info.txt").read_text() == (
        "title_id=0100123456789000\nkind=1\naspace=3\nsave=123\njournal=456\nromfs_dir=0\nnpdm_flags=07\n"
        "sys_res_mb=32\nspecial_svcs=bt,btm:u\ntitle=Juego S1\npublisher=NUP Studio\nversion=v0\n")
    assert X.nlauncher_kind(0x0400123456789000, 0x07, True) == 2                 # Switch 2
    assert X.nlauncher_kind(0x0100123456789000, 0x06, True) == 4                 # Switch 1 de 32 bits
    assert X.nlauncher_kind(0x0400123456789000, 0x06, True) == 2


def test_salida_n_launcher(tmp_path):
    """En SALIDA: [TID][FILES][N-LAUNCHER]/switch/n-launcher/<titleid en minúscula>/game, sin covers (no las usa)."""
    from types import SimpleNamespace as P
    from nupstudio.core import archive, covers
    _tree(tmp_path, {"base/exefs/main": _nso(1, True), "base/romfs/a.txt": b"A"})
    pkgs = [P(kind=F.Kind.BASE, version=0, path=str(tmp_path / "base"))]
    site = tmp_path / "site"
    dsts = archive.publish_nlauncher(pkgs, "0400ABCD12340000", str(site), "Juego", "NUP Studio", "v0", b"ICON", None)
    home = site / "SALIDA" / "[0400ABCD12340000]" / "[0400ABCD12340000][FILES][N-LAUNCHER]" / "switch" / "n-launcher"
    assert dsts[0] == str(home / "0400abcd12340000")
    assert (home / "cache" / "0400abcd12340000.jpg").read_bytes() == b"ICON"          # de donde lo lee su lista
    assert (home / "0400abcd12340000" / "game" / "icon.jpg").read_bytes() == b"ICON"
    assert "kind=2\n" in (home / "0400abcd12340000" / "game" / "info.txt").read_text()
    pr = P(final_nups=[], final_folders=[(archive.NLAUNCHER_TAG, dsts)])
    assert covers.console_dirs(pr) == []
