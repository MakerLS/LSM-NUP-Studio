# Avisos de terceros

NUP Studio se distribuye bajo la **GPL-3.0-or-later** (ver `LICENSE`). Incluye o se basa en el
trabajo de los proyectos siguientes, que conservan sus propias licencias.

## Código adaptado

### NX2-Flow — Olmectron
- <https://github.com/Olmectron/nx2-flow>
- `nupstudio/core/nx2flow.py` es una adaptación a Python de `menu/source/extract.cpp` del menú de
  NX2-Flow (funciones `PlanNup`, `LayOut`, `WriteStubs`, `WriteInfo` y `ClassifyKind` de `kind.h`).
  Genera la misma carpeta para LayeredFS que crea NX2-Flow en la consola.
- `nupstudio/core/nx2prep.py` es una adaptación a Python de `RunNupPrepare`, `MapNupFile` y `WriteNupMap`
  del mismo archivo: el juego «preparado», con el mapa `romfs.map` (versión 3) que lee el NUP donde está.
- Licencia del original: **GPL-2.0-or-later**. Copyright © Olmectron y colaboradores de NX2-Flow.
- Cambios: traducido de C++ a Python y adaptado para trabajar en PC desde una carpeta RAW o un NUP.

## Especificaciones y formatos implementados

### nup — a55uka
- <https://github.com/a55uka/nup>
- `nupstudio/core/format.py`, `reader.py` y `writer.py` implementan el formato descrito en su `SPEC.md`
  (NUP v1).
- Licencia: MIT. Copyright © 2026 a55uka.

### LZ4B (códec 2) — Olmectron / NX2-Flow
- <https://github.com/Olmectron/nx2-flow> (`docs/nup-lz4b.md`, `tools/nup_compress_lz4b.py`)
- La compresión LZ4B usa los mismos parámetros que su herramienta: bloques de 64 KiB, LZ4-HC nivel 9, y
  ExeFS y archivos de menos de 128 KiB en RAW.

### Formatos de Switch 1 (NCA, BKTR, PFS0, HFS0) — hactool, SciresM
- <https://github.com/SciresM/hactool>
- `nupstudio/core/nx1/` lee esos formatos con código propio, siguiendo la documentación pública
  (switchbrew) y hactool como referencia. Licencia de hactool: ISC. Copyright © 2018 SciresM.

### NCZ (NSZ/XCZ) — nsz, nicoboss
- <https://github.com/nicoboss/nsz>
- `nupstudio/core/nx1/ncz.py` deshace el formato NCZ igual que su descompresor (código propio).
  Licencia de nsz: MIT.

## Incluido en el programa compilado

| Componente | Licencia |
|---|---|
| [Qt for Python (PySide6)](https://www.qt.io/qt-for-python) / Qt 6 | LGPL-3.0 |
| [python-zstandard](https://github.com/indygreg/python-zstandard) (incluye zstd) | BSD-3-Clause |
| [python-lz4](https://github.com/python-lz4/python-lz4) (incluye LZ4) | BSD-3-Clause |
| [Pillow](https://python-pillow.org/) | MIT-CMU (HPND) |
| [comtypes](https://github.com/enthought/comtypes) (solo Windows: MTP) | MIT |
| [cryptography](https://cryptography.io/) (incluye OpenSSL) | Apache-2.0 o BSD-3-Clause |
| [7-Zip](https://www.7-zip.org/) `7zr.exe` © Igor Pavlov | GNU LGPL (`nupstudio/assets/bin/7-Zip-License.txt`) |
| [PyInstaller](https://pyinstaller.org/) (cargador del `.exe`) | GPL-2.0 con excepción para el cargador |
| Python | PSF License |

Las bibliotecas de Qt van como archivos separados en `_internal\` (no integradas en el `.exe`), así que
se pueden sustituir por otras versiones compatibles, como permite la LGPL.

## NUP Uplink (el NRO para Switch 2, en `NUP-Uplink`)

| Componente | Licencia |
|---|---|
| [ounce-mtp](https://github.com/asuasu/ounce-mtp) © asuasu: su parte USB y MTP y su modo de partidas guardadas (`saves.c`, 0.0.4) | MIT (`NUP-Uplink/third_party/ounce-mtp-LICENSE.txt`) |
| [stb_truetype y stb_image](https://github.com/nothings/stb) © Sean Barrett | Dominio público / MIT |
| [DejaVu Sans](https://dejavu-fonts.github.io/) (fuente de reserva) | Licencia Bitstream Vera / DejaVu |
| [libounce](https://github.com/ouncebrew/libounce) / libnx | ISC |
