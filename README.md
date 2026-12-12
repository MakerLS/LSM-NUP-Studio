# LSM NUP Studio

Aplicación de escritorio para Windows que **verifica, extrae y crea archivos `.nup`**, el contenedor
NUP v1 de los dumps sin cifrar de Nintendo Switch y Switch 2, y los deja listos para la consola: un
NUP para **N Launcher** y/o una carpeta para **nx2-flow**.

Versión 1.0 · Windows 10/11 de 64 bits · Portátil: no se instala y lo guarda todo en su propia carpeta.
Interfaz en español, English, Français, Deutsch, Italiano y Português.

## Qué hace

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

## Cómo lo hace

- **Verificación obligatoria.** Antes de tocar un NUP se comprueban su estructura, su índice y el
  SHA-256 de cada archivo. Todo NUP que crea el programa se verifica también antes de copiarlo.
- **Formato NUP v1 de la especificación oficial.** RAW y Zstd siguen la SPEC v1. LZ4B, la extensión de
  nx2-flow, usa sus mismos parámetros: bloques de 64 KiB en LZ4-HC, con ExeFS y archivos pequeños en RAW.
- **Mismo camino en las dos pestañas.** Siempre se trabaja desde una carpeta RAW y se generan dos cosas:
  - `TUNEADOS\[TitleID]\`: tu copia, siempre el NUP en RAW, con su `info.txt` e icono.
  - `SALIDA\[TitleID]\`: lo que llevas a la consola, según las opciones elegidas.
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

## Aviso

- **No contiene nada de Nintendo.** Ni claves (`prod.keys`), ni firmware, ni juegos, ni archivos de
  sistema, ni contenido protegido. Solo trabaja con **dumps propios y ya descifrados**. No descifra nada
  ni sirve para saltarse ninguna protección.
- **Las imágenes las descargas tú.** Los iconos y banners que se buscan en Ajustes los descarga cada
  usuario en el momento desde fuentes públicas; el programa no los trae incluidos.
- **No está afiliado a Nintendo.** Este proyecto no está patrocinado ni aprobado por Nintendo.
  *Nintendo Switch* es una marca registrada de Nintendo.
- **Es la primera versión.** Está probada, pero puede tener errores. Guarda siempre copia de tus dumps.

## Agradecimientos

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

---

Licencia GPL-3.0-or-later ([`LICENSE`](LICENSE)). Avisos y licencias de terceros:
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
