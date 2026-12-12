# Avisos de terceros

LSM NUP Studio se distribuye bajo la **GPL-3.0-or-later** (ver `LICENSE`). Incluye o se basa en el
trabajo de los proyectos siguientes, que conservan sus propias licencias.

## Código adaptado

### nx2-flow — Olmectron
- <https://github.com/Olmectron/nx2-flow>
- `nupstudio/core/nx2flow.py` es una adaptación a Python de `menu/source/extract.cpp` del menú de
  nx2-flow (funciones `PlanNup`, `LayOut`, `WriteStubs` y `WriteInfo`). Genera la misma carpeta para
  LayeredFS que crea nx2-flow en la consola.
- Licencia del original: **GPL-2.0-or-later**. Copyright © Olmectron y colaboradores de nx2-flow.
- Cambios: traducido de C++ a Python y adaptado para trabajar en PC desde una carpeta RAW o un NUP.

## Especificaciones y formatos implementados

### nup — a55uka
- <https://github.com/a55uka/nup>
- `nupstudio/core/format.py`, `reader.py` y `writer.py` implementan el formato descrito en su `SPEC.md`
  (NUP v1).
- Licencia: MIT. Copyright © 2026 a55uka.

### LZ4B (códec 2) — Olmectron / nx2-flow
- <https://github.com/Olmectron/nx2-flow> (`docs/nup-lz4b.md`, `tools/nup_compress_lz4b.py`)
- La compresión LZ4B usa los mismos parámetros que su herramienta: bloques de 64 KiB, LZ4-HC nivel 9, y
  ExeFS y archivos de menos de 128 KiB en RAW.

## Incluido en el programa compilado

| Componente | Licencia |
|---|---|
| [Qt for Python (PySide6)](https://www.qt.io/qt-for-python) / Qt 6 | LGPL-3.0 |
| [python-zstandard](https://github.com/indygreg/python-zstandard) (incluye zstd) | BSD-3-Clause |
| [python-lz4](https://github.com/python-lz4/python-lz4) (incluye LZ4) | BSD-3-Clause |
| [Pillow](https://python-pillow.org/) | MIT-CMU (HPND) |
| [7-Zip](https://www.7-zip.org/) `7zr.exe` © Igor Pavlov | GNU LGPL (`nupstudio/assets/bin/7-Zip-License.txt`) |
| [PyInstaller](https://pyinstaller.org/) (cargador del `.exe`) | GPL-2.0 con excepción para el cargador |
| Python | PSF License |

Las bibliotecas de Qt van como archivos separados en `_internal\` (no integradas en el `.exe`), así que
se pueden sustituir por otras versiones compatibles, como permite la LGPL.
