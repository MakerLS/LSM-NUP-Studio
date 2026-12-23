# Cambios / Changelog

## 2.0

### Español

- **Nuevo nombre: NUP Studio** (y el NRO, **NUP Uplink**), versión 2.0.
- **Tema Matrix** (por defecto): verde fósforo sobre negro, letra monoespaciada, esquinas rectas y una lluvia de
  código animada en el fondo que solo cae por los huecos libres, nunca encima de nada. Se puede apagar en Ajustes;
  los temas oscuro y claro siguen ahí.
- **Barra lateral en recuadros**, uno por apartado, e **iconos nuevos** (chips, pistas y conexiones), también el del
  programa.
- **Convertir a NUP (Switch 1)**: NSP, NSZ, XCI y XCZ a NUP, con las claves de tu Switch 1 en `KEYS\prod.keys` (el de Switch 2 no sirve). Junta
  el juego base, la actualización más alta y sus DLC en un único NUP; la actualización se reconstruye
  entera sobre el juego base.
- **NUP Uplink** (NRO para Switch 2 con kaiHEN, en `NUP-Uplink`): la SD de la consola en el PC
  por USB (MTP), con pantalla propia (progreso, velocidad, espacio libre). Basado en ounce-mtp (MIT).
- **Carpeta N Launcher**: `switch\n-launcher\<id>\` con el juego ya extraído en `game\` (exefs, `romfs.bin` con
  la actualización, `info.txt`, icono) y cada DLC en `aoc\<índice>\`, como lo deja N Launcher en la consola para
  LayeredFS, en juegos de Switch 1 y de Switch 2. Se copia a la raíz de la SD y el juego sale en N Launcher, con
  su actualización y sus DLC, sin extraer nada.
- **Pasar a la SD** (Herramientas): busca la tarjeta SD de la Switch en los lectores del PC y la consola por MTP
  (NUP Uplink), y lista los juegos de SALIDA con una casilla por formato (NUP NX2-Flow, NUP N Launcher, carpeta
  NX2-Flow, carpeta N Launcher). Por defecto, la carpeta de N Launcher; los demás, solo si están en SALIDA.
- **Carpeta NX2-Flow con DLC**: cada DLC en `aoc/<id>/romfs.bin`, como las versiones nuevas de NX2-Flow.
- **Tipo de juego** en `info.txt` como NX2-Flow: los juegos de Switch 1 comprimidos con ZBIC ya no
  parecen de Switch 2.
- **Barra lateral por apartados**: SWITCH 2, SWITCH 1, HERRAMIENTAS y, abajo, Ajustes y Créditos.
- **Carátulas para NX2-Flow**: se componen al pasar el juego a la SD para NX2-Flow (icono en grande, nombre y
  editor) y van a `nx2-flow\covers` de la SD. SALIDA no las lleva.
- **Metadatos más simples** en Extraer, Crear y Convertir: solo el icono, que se puede poner
  desde un archivo o un enlace (y recortar). Título, versión y Build ID salen del juego sin tocarlos.
- **Icono de la eShop** solo si el juego no trae el suyo.
- **titledb al día**: se actualiza solo al abrir el programa.
- **Pasar a la SD** en el apartado ARCHIVOS: se elige **para qué lanzador** (N Launcher o NX2-Flow) y se deja como lo
  quiere. «Juegos Preparados»: una columna por conversión de NUP (RAW, ZSTD MIN/MED/MAX, LZ4B) y la carpeta extraída
  de ese lanzador; uno por juego. Para N Launcher, el NUP va a su carpeta de juegos. Para NX2-Flow, el NUP RAW o LZ4B
  va **preparado** (en `nx2-flow\games\<Juego>\`, con su código y `romfs.map`: LayeredFS sin desempaquetar, sin ocupar
  el doble), el ZSTD tal cual, y con sus carátulas. **Lanzadores**: la versión de N Launcher y de NX2-Flow que hay en
  la SD, la última oficial de GitHub y, si es más nueva, un botón para ponerla (NX2-Flow parte de la 0.9.0, la mínima
  para los NUP preparados; después, solo oficiales).
- **Formato recomendado** para cada lanzador, en naranja, en Extraer, Crear, Convertir y Lanzadores: N Launcher,
  su carpeta; NX2-Flow, el NUP LZ4B (que se prepara al pasarlo a la SD).
- **NUP Uplink, partidas guardadas** (X): antes de mostrarlas sale un aviso que hay que aceptar, porque desde el PC
  se pueden reemplazar y borrar y no se puede deshacer.
- **NUP Uplink en los 6 idiomas de NUP Studio** (español, inglés, francés, alemán, italiano y portugués), según el
  idioma de la consola; con cualquier otro, en inglés.
- Las carpetas NX2-Flow y N Launcher ya no llevan el `.listing` del dump (como las que hacen ellos desde el NUP).
- Los nombres, siempre así: **N Launcher** y **NX2-Flow**.
- **MASCARAS**: el marco del icono de los juegos de Switch 1 está en `MASCARAS\icono_switch1.png` junto al programa;
  para cambiarlo, sustituye ese PNG (si lo borras, vuelve el de fábrica).
- **Registro** en `logs\` (30 días) para encontrar fallos; nunca guarda claves.
- **El nombre del juego se puede cambiar** en Extraer, Crear y Convertir (con «Restaurar» para volver al original):
  va al `.nup`, a las carpetas, al `info.txt` y al título que enseñan los lanzadores; el `control.nacp` no se toca.
- **LZ4B por defecto** en la compresión del NUP de Extraer, Crear y Convertir.

### English

- **New name: NUP Studio** (and the NRO, **NUP Uplink**), version 2.0.
- **Matrix theme** (default): phosphor green on black, monospace font, square corners and an animated code rain in
  the background that only falls through the empty space, never over anything. It can be turned off in Settings;
  the dark and light themes are still there.
- **Sidebar in boxes**, one per section, and **new icons** (chips, traces and connections), the program's too.
- **Convert to NUP (Switch 1)**: NSP, NSZ, XCI and XCZ to NUP, with your Switch 1 keys in `KEYS\prod.keys` (a Switch 2 one won't do). The
  base game, the highest update and its DLC go into a single NUP; the update is rebuilt in full on top
  of the base game.
- **NUP Uplink** (Switch 2 NRO for kaiHEN, in `NUP-Uplink`): the console's SD card on the PC
  over USB (MTP), with its own screen (progress, speed, free space). Based on ounce-mtp (MIT).
- **N Launcher folder**: `switch\n-launcher\<id>\` with the game already extracted in `game\` (exefs, `romfs.bin`
  with the update, `info.txt`, icon) and each DLC in `aoc\<index>\`, the way N Launcher leaves it on the console
  for LayeredFS, for Switch 1 and Switch 2 games. Copy it to the root of the SD card and the game shows up in
  N Launcher, with its update and DLC, with nothing to extract.
- **Copy to SD** (Tools): finds the Switch's SD card in the PC's card readers and the console over MTP
  (NUP Uplink), and lists the games in SALIDA with one checkbox per format (NUP NX2-Flow, NUP N Launcher,
  NX2-Flow folder, N Launcher folder). The N Launcher folder by default; the others only if they are in SALIDA.
- **NX2-Flow folder with DLC**: each DLC in `aoc/<id>/romfs.bin`, like the new versions of NX2-Flow.
- **Game kind** in `info.txt` like NX2-Flow: Switch 1 games compressed with ZBIC no longer look like
  Switch 2 games.
- **Sidebar in sections**: SWITCH 2, SWITCH 1, TOOLS and, at the bottom, Settings and Credits.
- **NX2-Flow covers**: composed when the game is copied to the SD card for NX2-Flow (large icon, name and
  publisher) and put in `nx2-flow\covers` on the SD card. SALIDA doesn't carry them.
- **Simpler metadata** in Extract, Create and Convert: just the icon, which can be set
  from a file or a link (and cropped). Title, version and Build ID come from the game untouched.
- **eShop icon** only when the game has none of its own.
- **titledb kept up to date**: it updates itself when the program starts.

- **Copy to SD** in the FILES section: you choose **which launcher** (N Launcher or NX2-Flow) and it is left the way
  that launcher wants it. «Prepared Games»: one column per NUP conversion (RAW, ZSTD MIN/MED/MAX, LZ4B) and that
  launcher's extracted folder; one per game. For N Launcher, the NUP goes to its games folder. For NX2-Flow, the RAW or
  LZ4B NUP goes **prepared** (in `nx2-flow\games\<Game>\`, with its code and `romfs.map`: LayeredFS without unpacking,
  without taking double the space), the ZSTD one as it is, and with its covers. **Launchers**: the N Launcher and
  NX2-Flow versions on the SD card, the latest official one on GitHub and, if newer, a button to put it there
  (NX2-Flow starts from 0.9.0, the minimum for prepared NUPs; after that, official ones only).
- **Recommended format** for each launcher, in orange, in Extract, Create, Convert and Launchers: N Launcher, its
  folder; NX2-Flow, the LZ4B NUP.
- **NUP Uplink, game saves** (X): a warning must be accepted before they are shown, since from the PC they can be
  replaced and deleted and that cannot be undone.
- **NUP Uplink in NUP Studio's 6 languages** (Spanish, English, French, German, Italian and Portuguese), following
  the console's language; with any other, in English.
- The NX2-Flow and N Launcher folders no longer carry the dump's `.listing` (like the ones they make from the NUP).
- The names, always like this: **N Launcher** and **NX2-Flow**.
- **MASCARAS**: the frame for Switch 1 game icons is `MASCARAS\icono_switch1.png` next to the program; to change
  it, replace that PNG (delete it and the default one comes back).
- **Log** in `logs\` (30 days) to track down problems; it never stores keys.
- **The game's name can be changed** in Extract, Create and Convert (with «Restore» to go back to the original): it
  goes into the `.nup`, the folders, `info.txt` and the title the launchers show; `control.nacp` is not touched.
- **LZ4B by default** for the NUP compression in Extract, Create and Convert.

## 1.0 — primera versión pública

- **Extraer NUP**: abre NUP enteros o en partes, verificación completa obligatoria (estructura, índice
  y SHA-256 de cada archivo), ficha con icono, título, editor, versión, Title ID y Build ID, y
  extracción a carpeta RAW.
- **Crear NUP**: detecta base / updates / DLC en la carpeta del dump, comprueba que sea RAW, lee los
  metadatos del juego y crea un único NUP con todo.
- **Salida** igual en las dos pestañas: TUNEADOS (siempre el NUP en RAW) y SALIDA con lo elegido:
  - NUP: RAW, ZSTD Mínima / Balanceada / Máxima, LZ4B o TODAS.
  - Carpeta: NX2-Flow, RAW o AMBAS.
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
  - Folder: NX2-Flow, RAW or BOTH.
  - SD card: exFAT or FAT32 (4 GiB parts).
- Console files already go in `nx2-flow\games\`: paste them as they are at the root of the SD card.
- Everything is rebuilt clean every time; cancelling or a failure leaves nothing half done.
- **Tools**: convert to LZ4B and back to RAW, split for FAT32 and join parts.
- Metadata and icon search (eShop, titledb, SteamGridDB).
- Interface in Spanish, English, French, German, Italian and Portuguese.
- Portable program: everything in its own folder.
