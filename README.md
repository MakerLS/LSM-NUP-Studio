# LSM NUP Studio

**[🇪🇸 Español](#español)** · **[🇬🇧 English](#english)**

## Español

Aplicación de escritorio para Windows que **verifica, extrae y crea archivos `.nup`**, el contenedor
NUP v1 de los dumps sin cifrar de Nintendo Switch 2, y los deja
listos para la consola: un NUP para **N Launcher** y/o una carpeta para **nx2-flow**.

Versión 1.0 · Windows 10/11 de 64 bits · Portátil: no se instala y lo guarda todo en su propia carpeta.
Interfaz en español, English, Français, Deutsch, Italiano y Português.

### Qué hace

| Pestaña | Qué hace |
|---|---|
| **Extraer NUP** | Abre un `.nup`, entero o en partes (`.001`, `.part1`, `.aa`, `.nu0` o carpeta `….nup` con `00`, `01`…), lo verifica entero y lo extrae a una carpeta RAW. Muestra icono, título, editor, versión, Title ID y Build ID. |
| **Crear NUP** | A partir de la carpeta de un dump (`base/`, `updates/<versión>/`, `dlc/<id>/`) detecta los paquetes, comprueba que la carpeta sea RAW y crea un único NUP con todo. |
| **Herramientas** | Convertir un NUP a LZ4B y volver a RAW, dividirlo en partes de 4000 MiB para FAT32 y unir partes. |
| **Ajustes** | Tema claro u oscuro y búsqueda de metadatos e iconos (Nintendo eShop, titledb, SteamGridDB). |
| **Créditos** | Los proyectos en los que se basa el programa. |

En las dos pestañas principales eliges qué se genera para la consola:

| Opción | Valores |
|---|---|
| **NUP** | **RAW** · ZSTD Mínima · ZSTD Balanceada · ZSTD Máxima · LZ4B · **TODAS** (un NUP de cada) |
| **Carpeta** | **NX2-FLOW** (exefs + `romfs.bin`) · RAW (`base/`, `updates/`, `dlc/` tal cual) · **AMBAS** |
| **Tarjeta SD** | **exFAT** · FAT32 (lo que pase de 4 GiB, en partes `00`, `01`…) |

### Cómo lo hace

- **Verificación obligatoria.** Antes de tocar un NUP se comprueban su estructura, su índice y el
  SHA-256 de cada archivo. Todo NUP que crea el programa se verifica también antes de copiarlo.
- **Formato NUP v1 de la especificación oficial.** RAW y Zstd siguen la SPEC v1. LZ4B, la extensión de
  nx2-flow, usa sus mismos parámetros: bloques de 64 KiB en LZ4-HC, con ExeFS y archivos pequeños en RAW.
- **Mismo camino en las dos pestañas.** Siempre se trabaja desde una carpeta RAW y se generan dos cosas:
  - `TUNEADOS\[TitleID]\`: tu copia, siempre el NUP en RAW, con su `info.txt` e icono.
  - `SALIDA\[TitleID]\`: lo que llevas a la consola, según las opciones elegidas. Cada NUP y la carpeta
    nx2-flow ya van dentro de `nx2-flow\games\`: copias el contenido de su carpeta a la raíz de la SD y
    listo, porque es la carpeta que usan por defecto nx2-flow y N Launcher.
- **Carpeta para nx2-flow igual que la de la consola.** Es la misma que genera nx2-flow al descomprimir
  un `.nup`: módulos de exefs con sus `.stub`, `romfs.bin` con la base y las actualizaciones encima,
  `info.txt` e icono.
- **Sin ocupar espacio de más.** Lo que no cambia se enlaza en lugar de copiarse (enlaces duros en NTFS),
  y la escritura va en paralelo.
- **Siempre limpio.** Antes de empezar se borra lo que hubiera de ese juego. Se escribe en temporales y
  solo se da por bueno al final: si cancelas o algo falla, no queda nada a medias.
- **Metadatos del propio juego.** Título, editor, versión e icono se leen de `control.nacp` y del dump.
  El Title ID sale de `main.npdm` y el Build ID de `exefs/main`. El Build ID se muestra pero no se puede
  cambiar, porque los trucos y mods dependen de él.

### Aviso

- **No contiene nada de Nintendo.** Ni claves (`prod.keys`), ni firmware, ni juegos, ni archivos de
  sistema, ni contenido protegido. Solo trabaja con **dumps propios y ya descifrados**. No descifra nada
  ni sirve para saltarse ninguna protección.
- **Las imágenes las descargas tú.** Los iconos y banners que se buscan en Ajustes los descarga cada
  usuario en el momento desde fuentes públicas; el programa no los trae incluidos.
- **No está afiliado a Nintendo.** Este proyecto no está patrocinado ni aprobado por Nintendo.
  *Nintendo Switch* es una marca registrada de Nintendo.
- **Es la primera versión.** Está probada, pero puede tener errores. Guarda siempre copia de tus dumps.

### Agradecimientos

Este programa no existiría sin lo que estas personas han compartido en GitHub. **Gracias a todas
ellas.**

| Proyecto | Autor | Qué hemos aprendido o tomado de él |
|---|---|---|
| [nup](https://github.com/a55uka/nup) | a55uka | La especificación del formato NUP v1 y su herramienta de referencia: el formato que este programa lee y escribe, la estructura `base/` · `updates/` · `dlc/` y el Zstd de nivel 3 de `nup pack`. |
| [nx2-flow](https://github.com/Olmectron/nx2-flow) | Olmectron | El códec LZ4B con sus mismos parámetros y el formato de la carpeta para LayeredFS: `romfs.bin`, módulos `.stub`, `info.txt`, nombre de la carpeta y `romfs.bin` en partes para FAT32. |
| [N Launcher](https://github.com/davidkalil10/n-launcher) | davidkalil10 | Cómo carga los NUP en la consola: por qué RAW es lo mejor, el NUP partido como carpeta `….nup` con `00`, `01`… y su lista de juegos probados. |
| [NX2 BreRun](https://github.com/byizmysh/nx2-brerun) | byizmysh | Los nombres de NUP partidos que se reconocen (`.001`, `.part1`, `.aa`, `.nu0`…) y las partes de 4000 MiB para FAT32. |
| [nup tool](https://github.com/TheGreatAion/nup-tool) | TheGreatAion | Avisar cuando un ejecutable de exefs está recortado (copia por FTP en modo texto) y mostrar los paquetes antes de empaquetar. |
| [NUP Extractor](https://github.com/SPIN0ZAi/nup-extractor) | SPIN0ZAi | Verificar el NUP antes de extraer y copiar el Title ID y el Build ID. |
| [NUPPacker](https://github.com/PastaLaPate/NUPPacker) | PastaLaPate | La detección automática de la estructura del dump al elegir la carpeta. |

Gracias también a [blawar/titledb](https://github.com/blawar/titledb) y a
[SteamGridDB](https://www.steamgriddb.com/), fuentes de metadatos e imágenes, y a los proyectos libres
sobre los que está hecho: [Qt / PySide6](https://www.qt.io/qt-for-python),
[python-zstandard](https://github.com/indygreg/python-zstandard),
[python-lz4](https://github.com/python-lz4/python-lz4), [Pillow](https://python-pillow.org/),
[7-Zip](https://www.7-zip.org/) y [PyInstaller](https://pyinstaller.org/).

*Asistido por Claude* ([Anthropic](https://www.anthropic.com/claude)).

## English

Windows desktop app that **verifies, extracts and creates `.nup` files**, the NUP v1 container for
decrypted Nintendo Switch 2 dumps, and gets them ready
for the console: a NUP for **N Launcher** and/or a folder for **nx2-flow**.

Version 1.0 · Windows 10/11 64-bit · Portable: no installation, everything is kept in its own folder.
Interface in Español, English, Français, Deutsch, Italiano and Português.

### What it does

| Tab | What it does |
|---|---|
| **Extract NUP** | Opens a `.nup`, whole or split (`.001`, `.part1`, `.aa`, `.nu0` or a `….nup` folder with `00`, `01`…), fully verifies it and extracts it to a RAW folder. Shows icon, title, publisher, version, Title ID and Build ID. |
| **Create NUP** | From a dump folder (`base/`, `updates/<version>/`, `dlc/<id>/`) it detects the packages, checks that the folder is RAW and creates a single NUP with everything. |
| **Tools** | Convert a NUP to LZ4B and back to RAW, split it into 4000 MiB parts for FAT32 and join parts. |
| **Settings** | Light or dark theme and metadata and icon search (Nintendo eShop, titledb, SteamGridDB). |
| **Credits** | The projects this program is based on. |

In the two main tabs you choose what is generated for the console:

| Option | Values |
|---|---|
| **NUP** | **RAW** · ZSTD Minimum · ZSTD Balanced · ZSTD Maximum · LZ4B · **ALL** (one NUP of each) |
| **Folder** | **NX2-FLOW** (exefs + `romfs.bin`) · RAW (`base/`, `updates/`, `dlc/` as they are) · **BOTH** |
| **SD card** | **exFAT** · FAT32 (anything over 4 GiB is split into parts `00`, `01`…) |

### How it works

- **Mandatory verification.** Before a NUP is touched, its structure, its index and the SHA-256 of every
  file are checked. Every NUP the program creates is also verified before it is copied anywhere.
- **NUP v1 format from the official specification.** RAW and Zstd follow SPEC v1. LZ4B, the nx2-flow
  extension, uses the same parameters as nx2-flow: 64 KiB LZ4-HC blocks, with ExeFS and small files kept RAW.
- **Same path in both tabs.** It always works from a RAW folder and generates two things:
  - `TUNEADOS\[TitleID]\`: your copy, always the RAW NUP, with its `info.txt` and icon.
  - `SALIDA\[TitleID]\`: what you take to the console, according to the chosen options. Every NUP and the
    nx2-flow folder already sit inside `nx2-flow\games\`: copy the contents of their folder to the root of
    the SD card and you're done, since that is the default folder of both nx2-flow and N Launcher.
- **nx2-flow folder identical to the console's.** It is the same folder nx2-flow creates when it unpacks
  a `.nup`: exefs modules with their `.stub` files, `romfs.bin` with the base and the updates on top,
  `info.txt` and icon.
- **No wasted space.** Whatever does not change is linked instead of copied (hard links on NTFS), and
  writing is done in parallel.
- **Always clean.** Anything previous for that game is deleted before starting. Everything is written to
  temporary files and only accepted at the end: if you cancel or something fails, nothing is left half done.
- **Metadata from the game itself.** Title, publisher, version and icon are read from `control.nacp` and
  the dump. The Title ID comes from `main.npdm` and the Build ID from `exefs/main`. The Build ID is shown
  but cannot be changed, because cheats and mods depend on it.

### Notice

- **It contains nothing owned by Nintendo.** No keys (`prod.keys`), no firmware, no games, no system
  files and no copyrighted content. It only works with **your own, already decrypted dumps**. It does not
  decrypt anything and cannot be used to bypass any protection.
- **You download the images yourself.** The icons and banners searched for in Settings are downloaded by
  each user at that moment from public sources; the program does not ship them.
- **Not affiliated with Nintendo.** This project is not sponsored or endorsed by Nintendo.
  *Nintendo Switch* is a registered trademark of Nintendo.
- **This is the first version.** It has been tested, but it may contain bugs. Always keep a copy of your dumps.

### Acknowledgements

This program would not exist without what these people have shared on GitHub. **Thank you all.**

| Project | Author | What we learned or took from it |
|---|---|---|
| [nup](https://github.com/a55uka/nup) | a55uka | The NUP v1 format specification and its reference tool: the format this program reads and writes, the `base/` · `updates/` · `dlc/` layout and the level-3 Zstd of `nup pack`. |
| [nx2-flow](https://github.com/Olmectron/nx2-flow) | Olmectron | The LZ4B codec with the same parameters and the LayeredFS folder format: `romfs.bin`, `.stub` modules, `info.txt`, folder name and `romfs.bin` split into parts for FAT32. |
| [N Launcher](https://github.com/davidkalil10/n-launcher) | davidkalil10 | How it loads NUPs on the console: why RAW is best, the split NUP as a `….nup` folder with `00`, `01`… and its list of tested games. |
| [NX2 BreRun](https://github.com/byizmysh/nx2-brerun) | byizmysh | The split NUP names that are recognised (`.001`, `.part1`, `.aa`, `.nu0`…) and the 4000 MiB parts for FAT32. |
| [nup tool](https://github.com/TheGreatAion/nup-tool) | TheGreatAion | Warning when an exefs executable is truncated (FTP copy in text mode) and showing the packages before packing. |
| [NUP Extractor](https://github.com/SPIN0ZAi/nup-extractor) | SPIN0ZAi | Verifying the NUP before extracting and copying the Title ID and Build ID. |
| [NUPPacker](https://github.com/PastaLaPate/NUPPacker) | PastaLaPate | Automatic detection of the dump layout when choosing the folder. |

Thanks also to [blawar/titledb](https://github.com/blawar/titledb) and
[SteamGridDB](https://www.steamgriddb.com/), sources of metadata and images, and to the free projects it
is built on: [Qt / PySide6](https://www.qt.io/qt-for-python),
[python-zstandard](https://github.com/indygreg/python-zstandard),
[python-lz4](https://github.com/python-lz4/python-lz4), [Pillow](https://python-pillow.org/),
[7-Zip](https://www.7-zip.org/) and [PyInstaller](https://pyinstaller.org/).

*Assisted by Claude* ([Anthropic](https://www.anthropic.com/claude)).

---

Licencia / License: GPL-3.0-or-later ([`LICENSE`](LICENSE)). Avisos y licencias de terceros / Third-party
notices: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
