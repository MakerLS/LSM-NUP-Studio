# Cambios / Changelog

## 1.0 — primera versión pública

- **Extraer NUP**: abre NUP enteros o en partes, verificación completa obligatoria (estructura, índice
  y SHA-256 de cada archivo), ficha con icono, título, editor, versión, Title ID y Build ID, y
  extracción a carpeta RAW.
- **Crear NUP**: detecta base / updates / DLC en la carpeta del dump, comprueba que sea RAW, lee los
  metadatos del juego y crea un único NUP con todo.
- **Salida** igual en las dos pestañas: TUNEADOS (siempre el NUP en RAW) y SALIDA con lo elegido:
  - NUP: RAW, ZSTD Mínima / Balanceada / Máxima, LZ4B o TODAS.
  - Carpeta: NX2-FLOW, RAW o AMBAS.
  - Tarjeta SD: exFAT o FAT32 (partes de 4 GiB).
- Lo de la consola ya va en `nx2-flow\games\`: se pega tal cual en la raíz de la SD.
- Todo se rehace limpio cada vez; cancelar o un fallo no dejan nada a medias.
- **Herramientas**: convertir a LZ4B y volver a RAW, dividir para FAT32 y unir partes.
- Búsqueda de metadatos e iconos (eShop, titledb, SteamGridDB).
- Interfaz en español, inglés, francés, alemán, italiano y portugués.
- Programa portátil: todo en su propia carpeta.

### English

- **Extract NUP**: opens whole or split NUPs, mandatory full verification (structure, index and SHA-256 of
  every file), info card with icon, title, publisher, version, Title ID and Build ID, and extraction to a
  RAW folder.
- **Create NUP**: detects base / updates / DLC in the dump folder, checks that it is RAW, reads the game's
  metadata and creates a single NUP with everything.
- **Same output** in both tabs: TUNEADOS (always the RAW NUP) and SALIDA with what you choose:
  - NUP: RAW, ZSTD Minimum / Balanced / Maximum, LZ4B or ALL.
  - Folder: NX2-FLOW, RAW or BOTH.
  - SD card: exFAT or FAT32 (4 GiB parts).
- Console files already go in `nx2-flow\games\`: paste them as they are at the root of the SD card.
- Everything is rebuilt clean every time; cancelling or a failure leaves nothing half done.
- **Tools**: convert to LZ4B and back to RAW, split for FAT32 and join parts.
- Metadata and icon search (eShop, titledb, SteamGridDB).
- Interface in Spanish, English, French, German, Italian and Portuguese.
- Portable program: everything in its own folder.
