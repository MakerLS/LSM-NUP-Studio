"""Edición pública: el campo «Editor» siempre es «NUP Studio»."""
from __future__ import annotations

NAME = "NUP Studio"
FIXED_EDITOR: str | None = "NUP Studio"

PUBLISH = False                           # sin pestaña de publicar: no se enseña el banner
MOVE_TO_LIBRARY = False                   # tras publicar, TUNEADOS\\[TID] pasa a la juegoteca (Ajustes)


def extra_pages():
    return []
