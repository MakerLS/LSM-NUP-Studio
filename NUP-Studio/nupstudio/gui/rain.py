"""Lluvia de código (tema Matrix): caracteres que caen por el fondo de la ventana, por detrás de todo.

Solo se pinta en los huecos libres: nunca dentro ni encima de recuadros, tarjetas, botones, textos o tablas (con un
margen alrededor de cada uno). Es el fondo de la ventana (RainRoot), así que lo demás siempre queda por encima.
"""
from __future__ import annotations

import random

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import (QAbstractButton, QAbstractScrollArea, QAbstractSpinBox, QComboBox, QFrame, QLabel,
                               QLineEdit, QProgressBar, QWidget)

CHARS = [chr(c) for c in range(0xFF66, 0xFF9E)] + list("0123456789:.=*+-<>¦")
SIZE = 15            # tamaño de la letra (px)
LEVELS = 8           # brillos de la estela
FPS_MS = 90          # cada cuánto cae un paso
MARGIN = 8           # separación de la lluvia con cada elemento
CONTENT = (QAbstractButton, QAbstractScrollArea, QAbstractSpinBox, QComboBox, QLineEdit, QProgressBar)


class _Col:
    __slots__ = ("x", "y", "speed", "length", "chars", "tick")

    def __init__(self, x: int, h: int, step: int, rnd: random.Random, start: bool):
        self.x = x
        self.reset(h, step, rnd, start)

    def reset(self, h: int, step: int, rnd: random.Random, start: bool = False):
        self.length = rnd.randint(8, 24)
        self.y = rnd.uniform(-h * 0.2, h) if start else -rnd.uniform(0, h * 0.6)
        self.speed = rnd.uniform(0.35, 1.0) * step
        self.chars = [rnd.randrange(len(CHARS)) for _ in range(self.length)]
        self.tick = 0


class RainRoot(QWidget):
    """El fondo de la ventana: su color y, si está encendida, la lluvia."""

    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self._on = False
        self._bg = QColor("#010803")
        self._glyphs: list[list[QPixmap]] = []
        self._cols: list[_Col] = []
        self._rnd = random.Random()
        self._free = QRegion()
        self._step = int(SIZE * 1.2)
        self._timer = QTimer(self)
        self._timer.setInterval(FPS_MS)
        self._timer.timeout.connect(self._advance)
        self._tick = 0

    # ---------------------------------------------------------------- encender / apagar
    def set_rain(self, on: bool, bg: str = "#010803", head: str = "#c8ffd4", tail: str = "#39ff6a") -> None:
        self._bg = QColor(bg)
        self._on = on
        if on:
            self._make_glyphs(QColor(head), QColor(tail))
            self._layout()
            self._timer.start()
        else:
            self._timer.stop()
            self._cols = []
        self.update()

    def _make_glyphs(self, head: QColor, tail: QColor) -> None:
        f = QFont()
        f.setFamilies(["MS Gothic", "Yu Gothic", "Meiryo", "Noto Sans CJK JP", "Noto Sans Mono CJK JP",
                       "Cascadia Mono", "Consolas", "monospace"])
        f.setPixelSize(SIZE)
        f.setBold(True)
        self._glyphs = []
        for i in range(LEVELS):
            # el primero (la cabeza) casi blanco; luego, del verde vivo al casi invisible
            if i == 0:
                col = QColor(head)
            else:
                k = (1 - (i - 1) / (LEVELS - 1)) ** 1.4
                col = QColor(int(self._bg.red() + (tail.red() - self._bg.red()) * k * 0.75),
                             int(self._bg.green() + (tail.green() - self._bg.green()) * k * 0.75),
                             int(self._bg.blue() + (tail.blue() - self._bg.blue()) * k * 0.75))
            row = []
            for ch in CHARS:
                pm = QPixmap(self._step, self._step)
                pm.fill(Qt.transparent)
                p = QPainter(pm)
                p.setFont(f)
                p.setPen(col)
                p.drawText(QRect(0, 0, self._step, self._step), Qt.AlignCenter, ch)
                p.end()
                row.append(pm)
            self._glyphs.append(row)

    def _layout(self) -> None:
        w, h = max(self.width(), 1), max(self.height(), 1)
        self._cols = []
        for x in range(0, w, self._step):
            if self._rnd.random() < 0.55:                   # no todas las columnas a la vez
                self._cols.append(_Col(x, h, self._step, self._rnd, True))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._on:
            self._layout()

    # ---------------------------------------------------------------- huecos libres
    def _occupied(self) -> QRegion:
        """Lo que no se toca: cada recuadro, tarjeta, control y texto visible, con margen."""
        reg = QRegion()
        for w in self.findChildren(QWidget):
            if not w.isVisible():
                continue
            if isinstance(w, QFrame) and not isinstance(w, (QLabel, QAbstractScrollArea)):
                if w.objectName() not in ("card", "navbox", "drop", "pill"):
                    continue                                # contenedores sin fondo: no ocupan
            elif isinstance(w, QLabel):
                if not (w.text() or w.pixmap() is not None and not w.pixmap().isNull()):
                    continue
            elif not isinstance(w, CONTENT):
                continue
            tl = w.mapTo(self, QPoint(0, 0))
            reg += QRect(tl.x() - MARGIN, tl.y() - MARGIN, w.width() + 2 * MARGIN, w.height() + 2 * MARGIN)
        return reg

    # ---------------------------------------------------------------- animación
    def _advance(self) -> None:
        if not self.isVisible() or self.window().isMinimized():
            return
        if self._tick % 5 == 0:                             # los huecos se recalculan cada medio segundo
            self._free = QRegion(self.rect()) - self._occupied()
        self._tick += 1
        h = self.height()
        for c in self._cols:
            c.y += c.speed
            c.tick += 1
            if c.tick % 3 == 0:                             # algún carácter cambia por el camino
                c.chars[self._rnd.randrange(c.length)] = self._rnd.randrange(len(CHARS))
            if c.y - c.length * self._step > h:
                c.reset(h, self._step, self._rnd)
        self.update(self._free)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(e.rect(), self._bg)
        if not (self._on and self._cols and self._glyphs):
            return
        p.setClipRegion(self._free & e.region())
        step = self._step
        for c in self._cols:
            head = int(c.y) // step * step
            for k in range(c.length):
                y = head - k * step
                if y < -step or y > self.height():
                    continue
                level = 0 if k == 0 else min(LEVELS - 1, 1 + k * (LEVELS - 1) // c.length)
                p.drawPixmap(c.x, y, self._glyphs[level][c.chars[k]])
