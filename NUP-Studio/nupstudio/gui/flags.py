"""Banderas de los idiomas del programa, dibujadas con QPainter.

Windows no muestra las banderas emoji (🇪🇸 sale como «ES»), así que se pintan aquí: sin imágenes
que empaquetar y nítidas a cualquier escala de pantalla.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

W, H = 30, 20           # proporción 3:2 (la del dibujo; el icono se escala)


def _stripes(p: QPainter, colors: list[str], vertical: bool, weights: list[float] | None = None) -> None:
    weights = weights or [1] * len(colors)
    tot = sum(weights)
    pos = 0.0
    for c, w in zip(colors, weights):
        size = (W if vertical else H) * w / tot
        r = QRectF(pos, 0, size, H) if vertical else QRectF(0, pos, W, size)
        p.fillRect(r, QColor(c))
        pos += size


def _uk(p: QPainter) -> None:
    p.fillRect(QRectF(0, 0, W, H), QColor("#012169"))
    for width, color in ((6, "#FFFFFF"), (2.4, "#C8102E")):          # aspas (simplificadas, sin desfase)
        p.setPen(QPen(QColor(color), width))
        p.drawLine(QPointF(0, 0), QPointF(W, H))
        p.drawLine(QPointF(0, H), QPointF(W, 0))
    p.setPen(Qt.NoPen)
    p.fillRect(QRectF(W / 2 - 3.3, 0, 6.6, H), QColor("#FFFFFF"))   # cruz
    p.fillRect(QRectF(0, H / 2 - 3.3, W, 6.6), QColor("#FFFFFF"))
    p.fillRect(QRectF(W / 2 - 2, 0, 4, H), QColor("#C8102E"))
    p.fillRect(QRectF(0, H / 2 - 2, W, 4), QColor("#C8102E"))


def _pt(p: QPainter) -> None:
    _stripes(p, ["#046A38", "#DA291C"], vertical=True, weights=[2, 3])
    cx, cy = W * 2 / 5, H / 2                                      # esfera armilar (simplificada)
    p.setPen(QPen(QColor("#FFE900"), 1.4))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), 4.6, 4.6)
    path = QPainterPath()
    path.addRoundedRect(QRectF(cx - 2.4, cy - 2.8, 4.8, 5.6), 1.6, 1.6)
    p.fillPath(path, QColor("#FFFFFF"))
    p.setPen(QPen(QColor("#DA291C"), 1))
    p.drawRoundedRect(QRectF(cx - 2.4, cy - 2.8, 4.8, 5.6), 1.6, 1.6)


def _paint(code: str, p: QPainter) -> None:
    if code == "es":
        _stripes(p, ["#AA151B", "#F1BF00", "#AA151B"], vertical=False, weights=[1, 2, 1])
    elif code == "en":
        _uk(p)
    elif code == "fr":
        _stripes(p, ["#002654", "#FFFFFF", "#CE1126"], vertical=True)
    elif code == "de":
        _stripes(p, ["#000000", "#DD0000", "#FFCE00"], vertical=False)
    elif code == "it":
        _stripes(p, ["#009246", "#FFFFFF", "#CE2B37"], vertical=True)
    elif code == "pt":
        _pt(p)
    else:
        p.fillRect(QRectF(0, 0, W, H), QColor("#888888"))


def flag_pixmap(code: str, height: int = 16, scale: float = 2.0) -> QPixmap:
    """Bandera de «height» px de alto (3:2), dibujada a «scale»× para pantallas de alta densidad."""
    w, h = round(height * 1.5 * scale), round(height * scale)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), 2.5 * scale, 2.5 * scale)
    p.setClipPath(clip)
    p.scale(w / W, h / H)
    _paint(code, p)
    p.resetTransform()
    p.setClipping(False)
    p.setPen(QPen(QColor(0, 0, 0, 70), 1))                          # filete fino: se ve en tema claro
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 2.5 * scale, 2.5 * scale)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def flag_icon(code: str, height: int = 16) -> QIcon:
    return QIcon(flag_pixmap(code, height))
