# NUP Studio

**[🇪🇸 Español](#español)** · **[🇬🇧 English](#english)**

## Español

Aplicación de escritorio para Windows que **verifica, extrae y crea archivos `.nup`**, el contenedor
NUP v1 de los dumps sin cifrar de Nintendo Switch 2, y los deja
listos para la consola: un NUP para **N Launcher** y/o una carpeta para **NX2-Flow**. También convierte
juegos de Switch 1 (NSP, NSZ, XCI, XCZ) a NUP, con tus propias claves.

Versión 2.0 · Windows 10/11 de 64 bits · Portátil: no se instala y lo guarda todo en su propia carpeta.
Interfaz en Español, English, Français, Deutsch, Italiano y Português.

**Descarga** (en [Releases](../../releases/latest)):

`NUP_Studio_v2.0_Windows_x64.zip`: la carpeta `NUP Studio` con todo: `NUP Studio.exe`, `MASCARAS\icono_switch1.png`
(el marco del icono de Switch 1) y la carpeta `SD` con NUP Uplink, el NRO para la consola
(`SD\switch\nup-uplink\nup-uplink.nro`). **Copia el contenido de la carpeta `SD` en la raíz de la tarjeta SD.**

**El código**, en dos carpetas: [`NUP-Studio`](NUP-Studio) (la app: `build_exe.bat` la compila) y
[`NUP-Uplink`](NUP-Uplink) (el NRO, con su [README](NUP-Uplink/README.md): cómo se usa y cómo se compila).

### Qué hace

| Pestaña | Qué hace |
|---|---|
| **Extraer NUP** | Abre un `.nup`, entero o en partes (`.001`, `.part1`, `.aa`, `.nu0` o carpeta `….nup` con `00`, `01`…), lo verifica entero y lo extrae a una carpeta RAW. Muestra icono, título, editor, versión, Title ID y Build ID. |
| **Crear NUP** | A partir de la carpeta de un dump (`base/`, `updates/<versión>/`, `dlc/<id>/`) detecta los paquetes, comprueba que la carpeta sea RAW y crea un único NUP con todo. |
| **Convertir a NUP** (Switch 1) | Sueltas tus NSP, NSZ, XCI o XCZ (o una carpeta con ellos): se agrupan por juego (base + la actualización más alta + sus DLC) y cada juego se convierte en un único NUP. Necesita el `prod.keys` **de tu Switch 1** (no sirve el de Switch 2) en la carpeta `KEYS` junto al programa. |
| **Herramientas** | Convertir un NUP a LZ4B y volver a RAW, dividirlo en partes de 4000 MiB para FAT32 y unir partes. |
| **Pasar a la SD** | Busca la tarjeta SD sola (en un lector del PC o la consola por MTP con NUP Uplink) y se elige **para qué lanzador** (N Launcher o NX2-Flow). **Juegos Preparados**: los juegos de SALIDA con una columna por conversión de NUP (RAW, ZSTD MIN/MED/MAX, LZ4B) y las carpetas extraídas (N Launcher, NX2-Flow, RAW; la RAW va a la carpeta de juegos del lanzador elegido); uno por juego. Para NX2-Flow, el NUP RAW o LZ4B va preparado (con su código y `romfs.map`: LayeredFS sin desempaquetar) y con sus carátulas. **Lanzadores**: la versión de N Launcher y de NX2-Flow que hay en la SD frente a la última oficial de GitHub, con un botón para ponerla (NX2-Flow parte de la 0.9.0, la mínima para los NUP preparados), y el formato recomendado de cada uno. |
| **NUP Uplink** (NRO para Switch 2) | La app de la consola (con kaiHEN): deja ver la tarjeta SD desde el PC por el cable USB (MTP), con su propia pantalla (progreso, velocidad, espacio libre), para que Pasar a la SD copie sin sacar la tarjeta. También lista los juegos de la SD por formato y deja borrarlos, y tiene un modo de partidas guardadas (X), con un aviso que hay que aceptar antes, porque desde el PC se pueden reemplazar y borrar. |
| **Ajustes** | Tema claro u oscuro, carátulas para NX2-Flow y base de datos titledb. |
| **MASCARAS** (carpeta junto al programa) | `icono_switch1.png`: el marco del icono de los juegos de Switch 1. Para cambiarlo, sustituye el PNG; si lo borras, vuelve el de fábrica. |
| **Créditos** | Los proyectos en los que se basa el programa. |

En Extraer, Crear y Convertir eliges qué se genera para la consola:

| Opción | Valores |
|---|---|
| **NUP** | **RAW** · ZSTD Mínima · ZSTD Balanceada · ZSTD Máxima · LZ4B · **TODAS** (un NUP de cada) |
| **Carpeta** | **NX2-Flow** (exefs + `romfs.bin` + DLC en `aoc/`) · N Launcher (`switch\n-launcher\<id>\game`, ya extraído para LayeredFS) · RAW (`base/`, `updates/`, `dlc/` tal cual) · **TODAS** |
| **Tarjeta SD** | **exFAT** · FAT32 (lo que pase de 4 GiB, en partes `00`, `01`…) |

### Cómo lo hace

- **Verificación obligatoria.** Antes de tocar un NUP se comprueban su estructura, su índice y el
  SHA-256 de cada archivo. Todo NUP que crea el programa se verifica también antes de copiarlo.
- **Formato NUP v1 de la especificación oficial.** RAW y Zstd siguen la SPEC v1. LZ4B, la extensión de
  NX2-Flow, usa sus mismos parámetros: bloques de 64 KiB en LZ4-HC, con ExeFS y archivos pequeños en RAW.
- **Mismo camino en las dos pestañas.** Siempre se trabaja desde una carpeta RAW y se generan dos cosas:
  - `TUNEADOS\[TitleID]\`: tu copia, siempre el NUP en RAW, con su `info.txt` e icono.
  - `SALIDA\[TitleID]\`: lo que llevas a la consola, según las opciones elegidas. Cada NUP y la carpeta
    NX2-Flow ya van dentro de `nx2-flow\games\`: copias el contenido de su carpeta a la raíz de la SD y
    listo, porque es la carpeta que usan por defecto NX2-Flow y N Launcher.
- **Carpeta para NX2-Flow igual que la de la consola.** Es la misma que genera NX2-Flow al descomprimir
  un `.nup`: módulos de exefs con sus `.stub`, `romfs.bin` con la base y las actualizaciones encima,
  cada DLC en `aoc/<id>/romfs.bin`, `info.txt` e icono.
- **Sin ocupar espacio de más.** Lo que no cambia se enlaza en lugar de copiarse (enlaces duros en NTFS),
  y la escritura va en paralelo.
- **Siempre limpio.** Antes de empezar se borra lo que hubiera de ese juego. Se escribe en temporales y
  solo se da por bueno al final: si cancelas o algo falla, no queda nada a medias.
- **Switch 1: descifrado en tu PC, con tus claves de Switch 1.** Las claves son las de una **Switch 1**, sacadas de
  tu consola: el `prod.keys` de una Switch 2 no sirve para esto. El programa busca `KEYS\prod.keys` (y, si hace falta,
  `KEYS\title.keys`) junto al programa, siempre ahí. Descifra cada juego a una carpeta RAW temporal
  (la actualización se reconstruye entera sobre el juego base) y la empaqueta como Crear NUP. Los NSP,
  NSZ, XCI y XCZ originales no se tocan, y las claves nunca salen de tu PC.
- **Metadatos del propio juego.** Título, versión, Title ID (`main.npdm`) y Build ID (`exefs/main`) salen
  del juego tal cual, sin tocarlos. Lo único que puedes cambiar es el icono (va en el NUP y en la
  carpeta), desde un archivo de tu PC o un enlace.
- **Carátula para NX2-Flow, sola.** Al pasar un juego a la SD para NX2-Flow se pone `nx2-flow\covers\<TitleID>.jpg`
  (y la caja en `covers\full`), compuesta con el icono en grande y el nombre del juego. N Launcher no las usa.
  Se puede desactivar en Ajustes.
- **Icono.** El del propio juego; si no trae, se coge el de la Nintendo eShop por su Title ID.

### Aviso

- **No contiene nada de Nintendo.** Ni claves (`prod.keys`), ni firmware, ni juegos, ni archivos de
  sistema, ni contenido protegido. Trabaja con **tus propios dumps**. Para los juegos de Switch 1 descifra
  solo con **tus claves**, sacadas de tu consola y puestas por ti en la carpeta `KEYS`: el programa no las
  trae, no las pide a nadie y no las envía a ningún sitio.
- **Las imágenes las descargas tú.** Los iconos y banners que se buscan en Ajustes los descarga cada
  usuario en el momento desde fuentes públicas; el programa no los trae incluidos.
- **No está afiliado a Nintendo.** Este proyecto no está patrocinado ni aprobado por Nintendo.
  *Nintendo Switch* es una marca registrada de Nintendo.
- **Puede tener errores.** Está probado, pero guarda siempre copia de tus dumps y avisa en *Issues* si algo falla.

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
| [hactool](https://github.com/SciresM/hactool) | SciresM | Referencia del formato NCA para Switch 1: cabecera, claves, secciones AES-CTR y el RomFS de las actualizaciones (BKTR). |
| [nsz](https://github.com/nicoboss/nsz) | nicoboss | El formato NCZ de los NSZ/XCZ y cómo se deshace. |
| [ounce-mtp](https://github.com/asuasu/ounce-mtp) | asuasu | La base de NUP Uplink, el NRO para la consola: su parte USB y MTP, que deja ver la tarjeta SD desde el PC, y su modo de partidas guardadas. |

Gracias también a [blawar/titledb](https://github.com/blawar/titledb) y a
[SteamGridDB](https://www.steamgriddb.com/), fuentes de metadatos e imágenes, y a los proyectos libres
sobre los que está hecho: [Qt / PySide6](https://www.qt.io/qt-for-python),
[python-zstandard](https://github.com/indygreg/python-zstandard),
[python-lz4](https://github.com/python-lz4/python-lz4), [Pillow](https://python-pillow.org/), [cryptography](https://cryptography.io/),
[7-Zip](https://www.7-zip.org/) y [PyInstaller](https://pyinstaller.org/).

*Asistido por Claude* ([Anthropic](https://www.anthropic.com/claude)).

## English

Windows desktop app that **verifies, extracts and creates `.nup` files**, the NUP v1 container for
decrypted Nintendo Switch 2 dumps, and gets them ready
for the console: a NUP for **N Launcher** and/or a folder for **NX2-Flow**. It also converts Switch 1
games (NSP, NSZ, XCI, XCZ) to NUP, with your own keys.

Version 2.0 · Windows 10/11 64-bit · Portable: no installation, everything is kept in its own folder.
Interface in Español, English, Français, Deutsch, Italiano and Português.

**Download** (in [Releases](../../releases/latest)):

`NUP_Studio_v2.0_Windows_x64.zip`: the `NUP Studio` folder with everything: `NUP Studio.exe`,
`MASCARAS\icono_switch1.png` (the Switch 1 icon frame) and the `SD` folder with NUP Uplink, the console NRO
(`SD\switch\nup-uplink\nup-uplink.nro`). **Copy the contents of the `SD` folder to the root of the SD card.**

**The code**, in two folders: [`NUP-Studio`](NUP-Studio) (the app: `build_exe.bat` builds it) and
[`NUP-Uplink`](NUP-Uplink) (the NRO, with its [README](NUP-Uplink/README.md): how to use and build it, in Spanish).

### What it does

| Tab | What it does |
|---|---|
| **Extract NUP** | Opens a `.nup`, whole or split (`.001`, `.part1`, `.aa`, `.nu0` or a `….nup` folder with `00`, `01`…), fully verifies it and extracts it to a RAW folder. Shows icon, title, publisher, version, Title ID and Build ID. |
| **Create NUP** | From a dump folder (`base/`, `updates/<version>/`, `dlc/<id>/`) it detects the packages, checks that the folder is RAW and creates a single NUP with everything. |
| **Convert to NUP** (Switch 1) | Drop your NSP, NSZ, XCI or XCZ files (or a folder with them): they are grouped by game (base + the highest update + its DLC) and each game becomes a single NUP. It needs **your Switch 1's** `prod.keys` (a Switch 2 one won't do) in the `KEYS` folder next to the program. |
| **Tools** | Convert a NUP to LZ4B and back to RAW, split it into 4000 MiB parts for FAT32 and join parts. |
| **Send to SD** | Finds the SD card by itself (in a PC card reader, or the console over MTP with NUP Uplink) and you choose **which launcher** it is for (N Launcher or NX2-Flow). **Prepared games**: the SALIDA games with one column per NUP conversion (RAW, ZSTD MIN/MED/MAX, LZ4B) and the extracted folders (N Launcher, NX2-Flow, RAW); one per game. For NX2-Flow, the RAW or LZ4B NUP goes prepared (with its code and `romfs.map`: LayeredFS without unpacking) and with its covers. **Launchers**: the N Launcher and NX2-Flow version on the SD against the latest official one on GitHub, with a button to install it (NX2-Flow starts from 0.9.0, the minimum for prepared NUPs), and the recommended format for each. |
| **NUP Uplink** (Switch 2 NRO) | The console app (with kaiHEN): shows the SD card on the PC over the USB cable (MTP), with its own screen (progress, speed, free space), so Send to SD copies without taking the card out. It also lists the games on the SD by format and lets you delete them, and has a save data mode (X), behind a warning you must accept first, because from the PC they can be replaced and deleted. |
| **Settings** | Light or dark theme, NX2-Flow covers and the titledb database. |
| **MASCARAS** (folder next to the program) | `icono_switch1.png`: the frame of the Switch 1 games' icon. To change it, replace the PNG; if you delete it, the factory one comes back. |
| **Credits** | The projects this program is based on. |

In Extract, Create and Convert you choose what is generated for the console:

| Option | Values |
|---|---|
| **NUP** | **RAW** · ZSTD Minimum · ZSTD Balanced · ZSTD Maximum · LZ4B · **ALL** (one NUP of each) |
| **Folder** | **NX2-Flow** (exefs + `romfs.bin` + DLC in `aoc/`) · N Launcher (`switch\n-launcher\<id>\game`, already extracted for LayeredFS) · RAW (`base/`, `updates/`, `dlc/` as they are) · **ALL** |
| **SD card** | **exFAT** · FAT32 (anything over 4 GiB is split into parts `00`, `01`…) |

### How it works

- **Mandatory verification.** Before a NUP is touched, its structure, its index and the SHA-256 of every
  file are checked. Every NUP the program creates is also verified before it is copied anywhere.
- **NUP v1 format from the official specification.** RAW and Zstd follow SPEC v1. LZ4B, the NX2-Flow
  extension, uses the same parameters as NX2-Flow: 64 KiB LZ4-HC blocks, with ExeFS and small files kept RAW.
- **Same path in both tabs.** It always works from a RAW folder and generates two things:
  - `TUNEADOS\[TitleID]\`: your copy, always the RAW NUP, with its `info.txt` and icon.
  - `SALIDA\[TitleID]\`: what you take to the console, according to the chosen options. Every NUP and the
    NX2-Flow folder already sit inside `nx2-flow\games\`: copy the contents of their folder to the root of
    the SD card and you're done, since that is the default folder of both NX2-Flow and N Launcher.
- **NX2-Flow folder identical to the console's.** It is the same folder NX2-Flow creates when it unpacks
  a `.nup`: exefs modules with their `.stub` files, `romfs.bin` with the base and the updates on top,
  each DLC in `aoc/<id>/romfs.bin`, `info.txt` and icon.
- **No wasted space.** Whatever does not change is linked instead of copied (hard links on NTFS), and
  writing is done in parallel.
- **Always clean.** Anything previous for that game is deleted before starting. Everything is written to
  temporary files and only accepted at the end: if you cancel or something fails, nothing is left half done.
- **Switch 1: decrypted on your PC, with your Switch 1 keys.** The keys are those of a **Switch 1**, dumped from
  your console: a Switch 2 `prod.keys` won't work for this. The program looks for `KEYS\prod.keys` (and, if
  needed, `KEYS\title.keys`) next to the program, always there. It decrypts each game to a temporary RAW
  folder (the update is rebuilt in full on top of the base game) and packs it like Create NUP. The
  original NSP, NSZ, XCI and XCZ files are not touched, and the keys never leave your PC.
- **Metadata from the game itself.** Title, version, Title ID (`main.npdm`) and Build ID (`exefs/main`) are
  taken from the game as they are, untouched. The only thing you can change is the icon (it goes into
  the NUP and the folder), from a file on your PC or a link.
- **NX2-Flow cover, automatic.** When a game is sent to the SD for NX2-Flow it gets `nx2-flow\covers\<TitleID>.jpg`
  (and the case in `covers\full`), composed with the large icon and the game's name. N Launcher does not use
  them. It can be turned off in Settings.
- **Icon.** The game's own; if it has none, the Nintendo eShop one is taken by its Title ID.

### Notice

- **It contains nothing owned by Nintendo.** No keys (`prod.keys`), no firmware, no games, no system
  files and no copyrighted content. It works with **your own dumps**. For Switch 1 games it decrypts only
  with **your keys**, dumped from your console and placed by you in the `KEYS` folder: the program does
  not ship them, does not ask anyone for them and does not send them anywhere.
- **You download the images yourself.** The icons and banners searched for in Settings are downloaded by
  each user at that moment from public sources; the program does not ship them.
- **Not affiliated with Nintendo.** This project is not sponsored or endorsed by Nintendo.
  *Nintendo Switch* is a registered trademark of Nintendo.
- **It may contain bugs.** It has been tested, but always keep a copy of your dumps and report problems in *Issues*.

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
| [hactool](https://github.com/SciresM/hactool) | SciresM | NCA format reference for Switch 1: header, keys, AES-CTR sections and the RomFS of updates (BKTR). |
| [nsz](https://github.com/nicoboss/nsz) | nicoboss | The NCZ format of NSZ/XCZ files and how it is undone. |
| [ounce-mtp](https://github.com/asuasu/ounce-mtp) | asuasu | The base of NUP Uplink, the console NRO: its USB and MTP part, which shows the SD card on the PC, and its save data mode. |

Thanks also to [blawar/titledb](https://github.com/blawar/titledb) and
[SteamGridDB](https://www.steamgriddb.com/), sources of metadata and images, and to the free projects it
is built on: [Qt / PySide6](https://www.qt.io/qt-for-python),
[python-zstandard](https://github.com/indygreg/python-zstandard),
[python-lz4](https://github.com/python-lz4/python-lz4), [Pillow](https://python-pillow.org/), [cryptography](https://cryptography.io/),
[7-Zip](https://www.7-zip.org/) and [PyInstaller](https://pyinstaller.org/).

*Assisted by Claude* ([Anthropic](https://www.anthropic.com/claude)).

---

Licencia / License: GPL-3.0-or-later ([`LICENSE`](LICENSE)). Avisos y licencias de terceros / Third-party
notices: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
