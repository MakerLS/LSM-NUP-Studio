"""Edición pública: el campo «Editor» siempre es «LSM NUP Studio»."""
from __future__ import annotations

NAME = "LSM NUP Studio"
FIXED_EDITOR: str | None = "LSM NUP Studio"

MOVE_TO_LIBRARY = False                   # tras publicar, TUNEADOS\\[TID] pasa a la juegoteca (Ajustes)


def extra_pages():
    return []
