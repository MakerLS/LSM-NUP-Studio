"""Perfiles de compresión y recomendaciones de uso.

Resumen de por qué existen (de los loaders estudiados):
- Zstd (codec 1) guarda cada archivo como UN frame: para leer un trozo hay que
  descomprimir el archivo entero en RAM. El loader directo de NX2-Flow avisa a partir
  de 256 MiB por archivo y N Launcher prepara una caché en la SD para romfs
  comprimidos de más de 64 MiB (minutos de espera y GB extra de SD).
- LZ4B (codec 2) parte el archivo en bloques LZ4 de 64 KiB con tabla de offsets:
  lectura aleatoria O(1) con ~4,4 MiB de caché fija. Ideal para cargar directo.
  OJO: la SPEC oficial solo reserva el codec 2; herramientas "de referencia"
  (nup CLI de a55uka, nup-tool) rechazan estos archivos.
- ExeFS se deja siempre en RAW: arranque más rápido y lo exigen algunos loaders.
"""
from __future__ import annotations

from ..i18n import N_
from dataclasses import dataclass

from .format import Codec

KiB, MiB = 1 << 10, 1 << 20


@dataclass
class Policy:
    key: str
    name: str
    description: str
    exefs_raw: bool = True
    small_codec: int = Codec.RAW       # archivos < min_size
    min_size: int = 128 * KiB
    main_codec: int = Codec.ZSTD       # archivos medianos
    big_codec: int = Codec.ZSTD        # archivos >= big_threshold
    big_threshold: int = 256 * MiB
    zstd_level: int = 3
    lz4_level: int = 9                 # LZ4-HC 1..12
    min_saving_pct: float = 0.0        # si ahorra menos, se guarda RAW

    def codec_for(self, size: int, is_exefs: bool) -> int:
        if size == 0:
            return Codec.RAW
        if is_exefs and self.exefs_raw:
            return Codec.RAW
        if size < self.min_size:
            return self.small_codec
        if size >= self.big_threshold:
            return self.big_codec
        return self.main_codec


# Perfiles de EMPAQUETADO: solo lo que define la SPEC v1 oficial (a55uka/nup) y lo que
# produce su herramienta de referencia. Nada de inventos: así funciona en todos los loaders.
PROFILES: dict[str, Policy] = {p.key: p for p in [
    Policy("raw", "Sin compresión · RAW (recomendado)",
           "Todos los archivos sin comprimir: lo que mejor funciona en consola (el loader no gasta "
           "memoria descomprimiendo y carga más rápido). Es lo que se publica.",
           exefs_raw=True, small_codec=Codec.RAW, main_codec=Codec.RAW, big_codec=Codec.RAW),
    Policy("spec", "Estándar · Zstd 3 (ocupa menos)",
           "Exactamente lo que hace la herramienta oficial (nup pack): cada archivo en Zstd nivel 3, "
           "y en RAW si comprimido no ocupa menos. Compatible con todo. Ideal para guardar o publicar; los juegos grandes pueden necesitar más memoria al cargar.",
           exefs_raw=False, small_codec=Codec.ZSTD, min_size=1, main_codec=Codec.ZSTD,
           big_codec=Codec.ZSTD, zstd_level=3),
]}

# LZ4B (códec 2) NO es parte de la SPEC v1: es una extensión de NX2-Flow. Se ofrece aparte
# (Herramientas) para casos concretos, con los mismos parámetros que su script
# nup_compress_lz4b.py: bloques de 64 KiB, LZ4-HC 9, ExeFS y archivos < 128 KiB en RAW,
# y RAW también si un archivo no ahorra al menos un 5 %.
LZ4B = Policy("lz4b", N_("LZ4B · casos especiales (NX2-Flow)"),
              N_("Para juegos grandes que no arrancan por memoria con Zstd (p. ej. Cyberpunk 2077 en "
              "N Launcher). Lo leen NX2-Flow, N Launcher (0.0.33+) y BreRun; las herramientas "
              "de PC basadas en la SPEC oficial NO lo abren."),
              exefs_raw=True, small_codec=Codec.RAW, min_size=128 * KiB, main_codec=Codec.LZ4B,
              big_codec=Codec.LZ4B, lz4_level=9, min_saving_pct=5.0)

ALL_POLICIES: dict[str, Policy] = {**PROFILES, LZ4B.key: LZ4B}

# Niveles de Zstd para el NUP [ZSTD]. Todos cumplen la SPEC v1 (un frame estándar por archivo, con el
# tamaño en la cabecera; "nivel 3, se pueden usar más altos"). El nivel solo cambia el tiempo de
# empaquetado y el tamaño: descomprimir cuesta lo mismo. Sin niveles «ultra» (20-22): piden ventanas
# de hasta 128 MiB y más memoria en la consola al descomprimir.
ZSTD_LEVELS: dict[str, tuple[int, str]] = {
    "min": (1, N_("Mínima")),
    "med": (3, N_("Balanceada")),
    "max": (19, N_("Máxima")),
}
DEFAULT_ZSTD = "med"


def zstd_suffix(level: int) -> str:
    """Nivel -> sufijo de la carpeta publicada: [NUP][ZSTD][MIN|MED|MAX]."""
    for k, (lvl, _label) in ZSTD_LEVELS.items():
        if lvl == level:
            return k.upper()
    return f"L{level}"


def policy_for(key: str, zstd_level: int | None = None) -> Policy:
    """Perfil de una variante; para "spec" (Zstd) con el nivel elegido."""
    from dataclasses import replace
    p = ALL_POLICIES[key]
    return replace(p, zstd_level=zstd_level) if (key == "spec" and zstd_level) else p
