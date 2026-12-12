"""Metadatos editados: archivos de metadatos (icon.jpg, control.nacp) en la carpeta extraída."""
import io
import os

from PIL import Image

from nupstudio.core.metaedit import AppMeta, sidecar_files, write_sidecars


def _jpg(color):
    b = io.BytesIO()
    Image.new("RGB", (256, 256), color).save(b, "JPEG")
    return b.getvalue()


def test_sidecars_only_icon(tmp_path):
    app = AppMeta(title="X", publisher="LSM-2026", display_version="v0", icon=_jpg((1, 2, 3)))
    write_sidecars(str(tmp_path), app)
    assert os.listdir(tmp_path) == ["icon.jpg"]
    assert set(sidecar_files(app)) == {"icon.jpg"}

