"""Publicación: TUNEADOS/[TID]/[TID][NUP][…|FILES]/ tal cual, sin trocear; originales intactos."""
import hashlib
import os
import subprocess

import pytest

from nupstudio.core.archive import (bundle_name, find_7z, precheck, publish_dir,
                                    publish_nup, volumes_7z)
from nupstudio.core.parts import split_file

from test_core import TID, _pack, make_dump

TIDS = f"{TID:016X}"
need7z = pytest.mark.skipif(not find_7z(), reason="7-Zip no disponible")


def _tree(p):
    return sorted((os.path.relpath(os.path.join(r, f), p),
                   hashlib.sha256(open(os.path.join(r, f), "rb").read()).hexdigest())
                  for r, _d, fs in os.walk(p) for f in fs)


def test_names():
    assert bundle_name(TID) == f"[{TIDS}]"
    assert bundle_name(TIDS.lower(), "NUP") == f"[{TIDS}][NUP]"
    assert publish_dir("/s", TID, "FILES").replace("\\", "/") == f"/s/TUNEADOS/[{TIDS}]/[{TIDS}][FILES]"
    assert bundle_name(TID, "NUP][LZ4B") == f"[{TIDS}][NUP][LZ4B]"
    with pytest.raises(ValueError):
        bundle_name("xyz")


def test_publish_as_is_and_originals_untouched(tmp_path):
    d = make_dump(tmp_path)
    nup = str(tmp_path / "J [v0] [RAW].nup")
    _pack(d, nup, "raw")
    site = str(tmp_path)
    before_dump, before_nup = _tree(d), hashlib.sha256(open(nup, "rb").read()).hexdigest()
    nv = publish_nup([nup], TID, site)
    root = os.path.join(site, "TUNEADOS", f"[{TIDS}]")
    assert sorted(os.listdir(root)) == [f"[{TIDS}][NUP][RAW]"]                       # sin temporales
    # tal cual, sin trocear
    assert [os.path.basename(p) for p in nv] == ["J [v0] [RAW].nup"]
    assert open(nv[0], "rb").read() == open(nup, "rb").read()
    assert _tree(d) == before_dump and hashlib.sha256(open(nup, "rb").read()).hexdigest() == before_nup
    assert not os.path.exists(os.path.join(d, "icon.jpg"))                  # el original no recibe nada
    with pytest.raises(FileExistsError):
        precheck(site, TID, "NUP][RAW")
    with pytest.raises(FileExistsError):
        publish_nup([nup], TID, site)


def test_publish_split_nup_joins(tmp_path):
    d = make_dump(tmp_path)
    nup = str(tmp_path / "J.nup")
    _pack(d, nup, "raw")
    data = open(nup, "rb").read()
    parts = split_file(nup, 300_000)
    os.remove(nup)
    nv = publish_nup([parts[0]], TID, str(tmp_path))
    assert len(nv) == 1 and nv[0].endswith(os.path.join(f"[{TIDS}][NUP][RAW]", "J.nup"))
    assert open(nv[0], "rb").read() == data and all(map(os.path.exists, parts))


@need7z
def test_volumes_7z(tmp_path):
    """El troceado en volúmenes sigue disponible: al extraer sale el contenido tal cual."""
    d = make_dump(tmp_path)
    vols = volumes_7z(d, f"[{TIDS}][FILES]", 400_000, str(tmp_path / "out"))
    assert os.path.basename(vols[0]) == f"[{TIDS}][FILES].7z.001"
    x = tmp_path / "x"
    assert subprocess.run([find_7z(), "x", "-y", f"-o{x}", vols[0]], capture_output=True).returncode == 0
    assert _tree(x) == _tree(d)
