"""Lanzadores: la versión del NRO de la SD, lo último de GitHub y los archivos para la SD."""
import hashlib
import io
import json
import struct
import zipfile

import pytest

from nupstudio.core import launchers as L


def fake_nro(title: str, version: str) -> bytes:
    """Un NRO mínimo con su ASET y su NACP (título y versión donde los pone nacptool)."""
    image = 0x200
    head = bytearray(image)
    head[0x10:0x14] = b"NRO0"
    struct.pack_into("<I", head, 0x18, image)
    nacp = bytearray(0x4000)
    nacp[0:len(title)] = title.encode()
    nacp[0x3060:0x3060 + len(version)] = version.encode()
    aset = bytearray(0x38)
    aset[0:4] = b"ASET"
    struct.pack_into("<QQ", aset, 0x18, len(aset), len(nacp))
    return bytes(head) + bytes(aset) + bytes(nacp)


def test_nro_version():
    assert L.nro_version(fake_nro("N Launcher", "0.0.44")) == "0.0.44"
    assert L.nro_version(b"no es un nro" * 10) is None


def test_versions_compare():
    assert L.vkey("0.9.1") > L.vkey("0.8.2") > L.vkey("0.8.10"[:-1])
    assert L.vkey("0.0.45") > L.vkey("0.0.44")


class Sd:
    def __init__(self, files):
        self.files = files

    def read(self, rel, limit=1 << 20):
        return self.files.get(rel, b"")[:limit] or None


def web(nro: bytes, zip_bytes: bytes):
    sha = hashlib.sha256(nro).hexdigest()
    pages = {
        L.NL_MANIFEST: f"schema=1\nversion=0.0.45\nasset=n-launcher.nro\nsize={len(nro)}\nsha256={sha}\n".encode(),
        "https://github.com/davidkalil10/n-launcher/releases/download/v0.0.45/n-launcher.nro": nro,
        L.NX2_RELEASES: json.dumps([
            {"tag_name": "v0.9.1", "prerelease": True, "html_url": "p91", "assets": [
                {"name": "nx2-flow-0.9.1.zip", "browser_download_url": "https://x/pre91.zip", "size": 1}]},
            {"tag_name": "v0.9.0", "prerelease": True, "html_url": "p90", "assets": [
                {"name": "nx2-flow-0.9.0.zip", "browser_download_url": "https://x/nx2-flow-0.9.0.zip",
                 "size": len(zip_bytes), "digest": "sha256:" + hashlib.sha256(zip_bytes).hexdigest()},
                {"name": "nxflow-0.9.0-switch1.zip", "browser_download_url": "https://x/s1.zip", "size": 1},
                {"name": "kaihen-nx2-fork-20261208.1.zip", "browser_download_url": "https://x/k.zip", "size": 1}]},
            {"tag_name": "v0.8.2", "prerelease": False, "html_url": "p82", "assets": [
                {"name": "nx2-flow-0.8.2.zip", "browser_download_url": "https://x/nx2-flow-0.8.2.zip", "size": 9}]},
            {"tag_name": "v0.7.0", "prerelease": False, "assets": [
                {"name": "nx2-flow-0.7.0.zip", "browser_download_url": "https://x/old.zip", "size": 9}]},
        ]).encode(),
        "https://x/nx2-flow-0.9.0.zip": zip_bytes,
    }
    return lambda url, headers=None: pages[url]


def nx2_zip(top: str = "") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(top + "switch/nx2-flow/nx2-flow.nro", fake_nro("nx2-flow", "0.9.0"))
        z.writestr(top + "switch/nx2-flow/nx2-game.nro", b"loader")
        z.writestr(top + "nx2-flow/standin.nso", b"standin")
    return b.getvalue()


def test_check_and_install(tmp_path):
    nro, zb = fake_nro("N Launcher", "0.0.45"), nx2_zip()
    sd = Sd({"switch/n-launcher/n-launcher.nro": fake_nro("N Launcher", "0.0.44"),
             "switch/nx2-flow/nx2-flow.nro": fake_nro("nx2-flow", "0.8.2")})
    found = L.check_online(L.installed_versions(sd), web(nro, zb))
    nl, nx = found
    assert (nl.installed, nl.stable.version) == ("0.0.44", "0.0.45")
    assert (nx.installed, nx.stable.version, nx.base.version) == ("0.8.2", "0.8.2", "0.9.0")
    assert [r.version for r in nl.newer()] == ["0.0.45"]
    assert [r.version for r in nx.newer()] == ["0.9.0"]            # la mínima (pre-release), no la 0.9.1
    get = web(nro, zb)
    p = L.download(nl.stable, get, str(tmp_path / "nl"))
    assert L.files_to_install(nl, p, str(tmp_path / "nl")) == [(p, "switch/n-launcher/n-launcher.nro")]
    p = L.download(nx.base, get, str(tmp_path / "nx"))
    rels = sorted(r for _p, r in L.files_to_install(nx, p, str(tmp_path / "nx")))
    assert rels == ["nx2-flow/standin.nso", "switch/nx2-flow/nx2-flow.nro", "switch/nx2-flow/nx2-game.nro"]


def test_zip_with_top_folder_and_bad_download(tmp_path):
    la = L.Launcher("nx2flow", "NX2-Flow", "switch/nx2-flow/nx2-flow.nro")
    zp = tmp_path / "z.zip"
    zp.write_bytes(nx2_zip("nx2-flow-0.9.1/"))
    rels = sorted(r for _p, r in L.files_to_install(la, str(zp), str(tmp_path / "w")))
    assert "switch/nx2-flow/nx2-flow.nro" in rels
    bad = L.Release("1.0.0", "https://x/a.zip", 3, "00" * 32)
    with pytest.raises(ValueError):
        L.download(bad, lambda url, headers=None: b"abcd", str(tmp_path / "d"))
    with pytest.raises(ValueError):
        L.download(L.Release("1.0.0", "https://x/a.zip", 4, "00" * 32), lambda url, headers=None: b"abcd",
                   str(tmp_path / "d"))


def test_missing_on_sd():
    found = L.installed_versions(Sd({}))
    assert [la.installed for la in found] == [None, None]
    la = found[0]
    la.stable = L.Release("0.0.45", "u")
    assert [r.version for r in la.newer()] == ["0.0.45"]


def test_nx2flow_min_then_only_official():
    off, base = L.Release("0.8.2", "u"), L.Release("0.9.0", "b")
    la = L.Launcher("nx2flow", "NX2-Flow", "switch/nx2-flow/nx2-flow.nro", stable=off, base=base)
    for have, want in ((None, "0.9.0"), ("0.8.2", "0.9.0"), ("0.9.0", None), ("0.9.1", None)):
        la.installed = have
        assert [r.version for r in la.newer()] == ([want] if want else []), have
    la.stable = L.Release("1.0.0", "u")                  # ya hay una oficial que llega: esa, no la pre-release
    for have in (None, "0.8.2", "0.9.1"):
        la.installed = have
        assert [r.version for r in la.newer()] == ["1.0.0"], have
    la.installed = "1.0.0"
    assert la.newer() == []
