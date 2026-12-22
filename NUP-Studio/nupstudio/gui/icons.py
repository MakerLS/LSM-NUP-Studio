"""Iconos de línea (24×24, SVG dibujado aquí): chips, pistas de circuito y conexiones. Se pintan en el color del
tema (QIcon), y el logo sirve también para el icono del programa."""

_CHIP = ('<rect x="6" y="6" width="12" height="12" rx="1"/>'
         '<path d="M9 3v3M12 3v3M15 3v3M9 18v3M12 18v3M15 18v3M3 9h3M3 12h3M3 15h3M18 9h3M18 12h3M18 15h3"/>')

ICONS = {
    # el logo: chip con una N
    "logo": _CHIP + '<path d="M9.5 15V9l5 6V9" stroke-width="1.6"/>',
    # Extraer NUP: chip y una flecha que sale hacia abajo por una pista
    "unpack": ('<rect x="7.5" y="2.5" width="9" height="7" rx="1"/><path d="M5.5 4.5h2M5.5 7.5h2M16.5 4.5h2M16.5 7.5h2"/>'
               '<path d="M12 11v7"/><path d="M8.5 14.5l3.5 3.5 3.5-3.5"/><path d="M5 21h14"/>'),
    # Crear NUP: pistas que entran en un chip
    "pack": ('<rect x="7" y="12.5" width="10" height="9" rx="1"/><path d="M5 15h2M5 18h2M17 15h2M17 18h2"/>'
             '<path d="M12 2v8"/><path d="M8.5 6.5l3.5 3.5 3.5-3.5"/><circle cx="12" cy="17" r="1.2"/>'),
    # Convertir: dos chips unidos por pistas en los dos sentidos
    "convert": ('<rect x="2" y="7" width="5" height="10" rx="1"/><rect x="17" y="7" width="5" height="10" rx="1"/>'
                '<path d="M7 9.5h9M13.5 7l2.5 2.5-2.5 2.5"/><path d="M17 14.5H8M10.5 12L8 14.5l2.5 2.5"/>'),
    # Herramientas: placa con pistas y nodos
    "tools": ('<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 18h2M19 6h2M6 3v2M18 19v2"/><circle cx="8" cy="8" r="1.5"/><circle cx="16" cy="16" r="1.5"/>'
              '<circle cx="16" cy="8" r="1.5"/><path d="M9.5 8h5M16 9.5v5M8 9.5V14l2 2h4.5"/>'),
    # Pasar a la SD: tarjeta SD con contactos y una conexión
    "tosd": ('<path d="M7 2.5h8l4 4v15H7z"/><path d="M10 2.5v3M12.5 2.5v3M15 2.5v3"/>'
             '<path d="M3 15h7M7.5 12.5L10 15l-2.5 2.5"/><path d="M13 13h3M13 16h3M13 19h3"/>'),
    # Publicar: nodos conectados
    "network": ('<circle cx="5" cy="12" r="2.2"/><circle cx="18" cy="5" r="2.2"/><circle cx="18" cy="19" r="2.2"/>'
                 '<circle cx="13" cy="12" r="1.4"/><path d="M7.2 12h4.4M14.2 11l2.2-4.2M14.2 13l2.2 4.2"/>'),
    # Ajustes: chip con reguladores
    "settings": (_CHIP + '<path d="M9.5 9v6M14.5 9v6" stroke-width="1.2"/><path d="M8.5 11h2M13.5 13.5h2" stroke-width="1.8"/>'),
    "settings_net": ('<circle cx="5" cy="12" r="2"/><circle cx="12" cy="5" r="2"/><circle cx="12" cy="19" r="2"/>'
                    '<path d="M6.5 10.5l4-4M6.5 13.5l4 4"/><path d="M16 9v6M20 9v6" stroke-width="1.2"/>'
                    '<path d="M15 11h2M19 13.5h2" stroke-width="1.8"/>'),
    # Créditos: nodo central con conexiones (red de gente)
    "credits": ('<circle cx="12" cy="12" r="2.5"/><circle cx="4" cy="5" r="1.5"/><circle cx="20" cy="5" r="1.5"/>'
                '<circle cx="4" cy="19" r="1.5"/><circle cx="20" cy="19" r="1.5"/>'
                '<path d="M5.2 6.2l5 4M18.8 6.2l-5 4M5.2 17.8l5-4M18.8 17.8l-5-4"/>'),
}


def svg(name: str, color: str = "#39ff6a", width: float = 1.5) -> bytes:
    """El SVG del icono, en ese color."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="square" stroke-linejoin="miter">{ICONS[name]}</svg>').encode()


def pixmap(name: str, color: str, size: int = 22):
    """El icono a ese tamaño (dibujado al doble para pantallas con escala)."""
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg(name, color))).render(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def qicon(name: str, color: str, size: int = 22):
    from PySide6.QtGui import QIcon
    return QIcon(pixmap(name, color, size))
