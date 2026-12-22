"""Las pruebas no dejan nada en el repositorio: su registro y sus MASCARAS van a carpetas temporales."""
import os
import tempfile

os.environ.setdefault("NUPSTUDIO_LOG_DIR", tempfile.mkdtemp(prefix="nupstudio-tests-logs-"))
os.environ.setdefault("NUPSTUDIO_MASKS_DIR", tempfile.mkdtemp(prefix="nupstudio-tests-masks-"))
