"""Juegos de Switch 1 (NSP, NSZ, XCI, XCZ) -> carpeta RAW -> NUP.

Todo se descifra en el PC con TUS claves: KEYS\\prod.keys (y title.keys si hace falta), junto al programa.
El programa no lleva ninguna clave.

Formatos según la documentación pública de la consola (switchbrew) y las herramientas libres que los leen
(hactool, nsz). Ver THIRD_PARTY_NOTICES.md.
"""


class Nx1Error(Exception):
    """Error con mensaje para el usuario (ya traducido)."""
