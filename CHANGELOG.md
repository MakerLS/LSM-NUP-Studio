# Cambios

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
- Todo se rehace limpio cada vez; cancelar o un fallo no dejan nada a medias.
- **Herramientas**: convertir a LZ4B y volver a RAW, dividir para FAT32 y unir partes.
- Búsqueda de metadatos e iconos (eShop, titledb, SteamGridDB).
- Interfaz en español, inglés, francés, alemán, italiano y portugués.
- Programa portátil: todo en su propia carpeta.
