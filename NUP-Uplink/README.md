# NUP Uplink 2.0 (Switch 2)

NRO para Switch 2 con kaiHEN: la tarjeta SD de la consola aparece en el PC por USB como un
dispositivo MTP (como un móvil Android), para que NUP Studio copie los juegos de SALIDA.
Pantalla con la estética de NUP Studio (tema Matrix: verde sobre negro, con una lluvia de código
animada en el fondo que nunca pasa por encima de nada y que, mientras se copia un archivo, va más despacio
para no quitarle tiempo al USB): estado de la conexión, archivo que se está
copiando, progreso, velocidad, tiempo que queda, espacio libre en la SD y registro.

Los textos salen en el idioma de la consola: español, inglés, francés, alemán, italiano o portugués, como NUP
Studio (con cualquier otro idioma, en inglés).

Todo se puede usar con los botones o con la pantalla táctil: cada botón de abajo es un recuadro que se puede
tocar (también las pestañas, L y R), un juego se marca tocándolo y la lista se mueve arrastrando el dedo.

Basado en [ounce-mtp](https://github.com/asuasu/ounce-mtp) de asuasu (MIT): su parte USB y MTP
se mantiene tal cual; la pantalla es propia. Créditos y licencias en `third_party/`.

## Instalar y usar

1. Copia `nup-uplink.nro` a `sdmc:/switch/nup-uplink/` (o a `sdmc:/switch/`).
2. Con kaiHEN activo, ábrelo desde el menú homebrew.
3. Conecta la consola al PC con un cable USB de datos (mejor USB 3: unos 100 MiB/s; con USB 2,
   unos 26 MiB/s).

Dos apartados, con **L** / **R**:

- **MTP**: **+** salir · **Y** reiniciar el USB (o cancelar una transferencia atascada) · **X** cambiar
  entre la tarjeta SD y las partidas guardadas.
- **Juegos en la SD**: lista los juegos que hay en la tarjeta, una línea por cada formato en que esté
  (si un juego está en tres formatos, sale tres veces), cada formato recuadrado en su color:
  - **NUP · NX2-Flow** (dorado): en `nx2-flow/games/`.
  - **NUP · N Launcher** (naranja): en la carpeta de juegos de N Launcher (la de su `menu.cfg`).
  - **Carpeta NX2-Flow** (azul): `nx2-flow/games/<nombre>/`.
  - **Carpeta N Launcher** (morado): `switch/n-launcher/<titleid>/`, con los NSP de ese juego que haya en
    la carpeta de juegos de N Launcher (base, actualización y DLC).

  **A** marcar · **Y** todos / ninguno · **X** borrar lo marcado (pide confirmación). Mientras estás en
  este apartado, el USB queda en pausa.

  Se borra el juego en ese formato y lo que es solo suyo: de un NUP, también la caché que N Launcher
  prepara de sus archivos (`switch/n-launcher/content/<sha256>/`, si no la usa otro NUP). Cuando ya no
  queda ninguna copia de ese juego, también su icono en la caché de N Launcher, sus ajustes de N Launcher
  (`game.cfg`, mods…) y sus carátulas de NX2-Flow. **Las partidas nunca se tocan**: ni `save*`/`lfs-save*`
  de N Launcher, ni `/nx2/`, ni la carpeta `nx2-flow/<titleid>/` (partidas, mods y registros de NX2-Flow).

  **Juego en uso (puesto en un donante).** Al arrancar un juego, N Launcher / NX2-Flow mueven su código y
  sus archivos a `sdmc:/kaihen/contents/<donante>/`, y los devuelven la próxima vez que se abren. Mientras
  está ahí, el juego sale marcado **EN USO** y no se puede borrar. Con **B** («Liberar donante») el NRO lo
  devuelve a su carpeta igual que lo hace N Launcher: quita lo que añadió el arranque (sdk, main.npdm,
  módulos en huecos subsdk), devuelve `exefs`, `romfs.bin`…, borra las copias de mods y parches, restaura
  los mods propios del donante (`.kept`) y borra `nx2-flow/.layered`. Si el juego ya tiene otra copia en su
  carpeta (se volvió a copiar estando en uso), lo avisa y, si confirmas, se queda la de su carpeta y quita
  la del donante. No lo hace (y pide abrir N Launcher) si ese arranque cambió las partidas del donante, si
  el juego lo puso nx2-layered, o si el estado no se entiende.

Registro en `sdmc:/switch/nup-uplink/nup-uplink.log` (el de la vez anterior, `.log.1`).

## Límites (de la consola, no del NRO)

- **Nombres sin acentos ni eñes.** El sistema de archivos de la SD de Switch 2 crea nombres con
  caracteres no ASCII pero luego no los lista, así que se rechazan. NUP Studio los escribe
  sin acentos al copiar.
- Una transferencia a la vez. La carpeta `Nintendo` no se ve.

## Compilar

Con [ounce-devkit](https://github.com/ouncebrew/ounce-devkit) (devkitPro + libounce):

```sh
make
```

o con su imagen de Docker:

```sh
docker run --rm -v "$PWD:/build/nup-uplink" -w /build/nup-uplink ounce-devkit make
```
