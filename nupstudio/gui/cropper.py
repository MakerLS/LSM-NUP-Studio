"""Recortador de icono: elige un cuadrado dentro de cualquier imagen (banner, captura…)."""
from __future__ import annotations

from ..i18n import tr
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

from ..core.icons import normalize_icon
from .widgets import IconView, muted

HANDLE = 14


class CropCanvas(QWidget):
    """Muestra la imagen y un cuadrado de selección (en coordenadas de la imagen)."""
    changed = Signal()

    def __init__(self, img: QImage):
        super().__init__()
        self.img = img
        side = min(img.width(), img.height())
        # por defecto: cuadrado máximo centrado
        self.sel = QRectF((img.width() - side) / 2, (img.height() - side) / 2, side, side)
        self.setMinimumSize(520, 300)
        self.setMouseTracking(True)
        self._drag = None  # ("move"|"resize", punto_inicial, rect_inicial)

    # transformación imagen <-> widget
    def _geom(self) -> tuple[float, float, float]:
        s = min(self.width() / self.img.width(), self.height() / self.img.height())
        ox = (self.width() - self.img.width() * s) / 2
        oy = (self.height() - self.img.height() * s) / 2
        return s, ox, oy

    def _to_widget(self, r: QRectF) -> QRectF:
        s, ox, oy = self._geom()
        return QRectF(ox + r.x() * s, oy + r.y() * s, r.width() * s, r.height() * s)

    def _to_img(self, p) -> QPointF:
        s, ox, oy = self._geom()
        return QPointF((p.x() - ox) / s, (p.y() - oy) / s)

    def set_size(self, side: float) -> None:
        side = max(16.0, min(side, self.img.width(), self.img.height()))
        c = self.sel.center()
        self.sel = QRectF(c.x() - side / 2, c.y() - side / 2, side, side)
        self._clamp()

    def _clamp(self) -> None:
        r = self.sel
        x = min(max(0.0, r.x()), self.img.width() - r.width())
        y = min(max(0.0, r.y()), self.img.height() - r.height())
        self.sel = QRectF(x, y, r.width(), r.height())
        self.update()
        self.changed.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s, ox, oy = self._geom()
        target = QRectF(ox, oy, self.img.width() * s, self.img.height() * s)
        p.drawImage(target, self.img)
        w = self._to_widget(self.sel)
        shade = QPainterPath()
        shade.addRect(target)
        hole = QPainterPath()
        hole.addRect(w)
        p.fillPath(shade.subtracted(hole), QColor(0, 0, 0, 150))
        p.setPen(QPen(QColor("#f1bf00"), 2))
        p.drawRect(w)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1, Qt.DashLine))
        for k in (1, 2):  # regla de tercios
            p.drawLine(QPointF(w.left() + w.width() * k / 3, w.top()), QPointF(w.left() + w.width() * k / 3, w.bottom()))
            p.drawLine(QPointF(w.left(), w.top() + w.height() * k / 3), QPointF(w.right(), w.top() + w.height() * k / 3))
        p.setBrush(QColor("#c60b1e"))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(w.right() - HANDLE / 2, w.bottom() - HANDLE / 2, HANDLE, HANDLE))

    def _on_handle(self, pos) -> bool:
        w = self._to_widget(self.sel)
        return abs(pos.x() - w.right()) < HANDLE and abs(pos.y() - w.bottom()) < HANDLE

    def mousePressEvent(self, e):
        pos = e.position()
        if self._on_handle(pos):
            self._drag = ("resize", self._to_img(pos), QRectF(self.sel))
        elif self._to_widget(self.sel).contains(pos):
            self._drag = ("move", self._to_img(pos), QRectF(self.sel))
        else:  # clic fuera: centrar ahí
            c = self._to_img(pos)
            self.sel.moveCenter(c)
            self._clamp()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if not self._drag:
            self.setCursor(Qt.SizeFDiagCursor if self._on_handle(pos)
                           else Qt.SizeAllCursor if self._to_widget(self.sel).contains(pos) else Qt.CrossCursor)
            return
        mode, start, r0 = self._drag
        cur = self._to_img(pos)
        d = cur - start
        if mode == "move":
            self.sel = QRectF(r0.x() + d.x(), r0.y() + d.y(), r0.width(), r0.height())
        else:
            side = max(16.0, r0.width() + max(d.x(), d.y()))
            side = min(side, self.img.width() - r0.x(), self.img.height() - r0.y())
            self.sel = QRectF(r0.x(), r0.y(), side, side)
        self._clamp()

    def mouseReleaseEvent(self, _e):
        self._drag = None

    def wheelEvent(self, e):
        f = 0.93 if e.angleDelta().y() > 0 else 1.07
        self.set_size(self.sel.width() * f)

    def cropped(self) -> QImage:
        return self.img.copy(self.sel.toAlignedRect())


def _qimage_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


class CropDialog(QDialog):
    """Devuelve (con exec()) el icono final en self.result_bytes (JPEG 256×256)."""

    def __init__(self, data: bytes, parent=None, title: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(title or tr("Elegir la parte del icono"))
        self.resize(900, 600)
        img = QImage.fromData(data)
        if img.isNull():
            raise ValueError(tr("No se pudo leer la imagen"))
        self.result_bytes: bytes | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(muted(tr("Arrastra el cuadrado para moverlo, la esquina roja (o la rueda del ratón) para "
                               "cambiar su tamaño, o haz clic en otra zona para centrarlo allí. "
                               "Imagen original: {w}×{h} px.", w=img.width(), h=img.height())))
        row = QHBoxLayout()
        self.canvas = CropCanvas(img)
        row.addWidget(self.canvas, 1)
        side = QVBoxLayout()
        side.addWidget(QLabel(tr("Vista previa")))
        self.preview = IconView(180)
        side.addWidget(self.preview)
        self.size_lbl = muted("")
        side.addWidget(self.size_lbl)
        side.addWidget(QLabel(tr("Tamaño")))
        self.slider = QSlider(Qt.Horizontal)
        mx = min(img.width(), img.height())
        self.slider.setRange(16, mx)
        self.slider.setValue(mx)
        self.slider.valueChanged.connect(lambda v: self.canvas.set_size(v))
        side.addWidget(self.slider)
        b = QPushButton(tr("Cuadrado máximo centrado"))
        b.clicked.connect(self._reset)
        side.addWidget(b)
        side.addStretch()
        row.addLayout(side)
        lay.addLayout(row, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Usar como icono"))
        bb.button(QDialogButtonBox.Ok).setObjectName("primary")
        bb.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.canvas.changed.connect(self._update_preview)
        self._update_preview()

    def _reset(self):
        img = self.canvas.img
        side = min(img.width(), img.height())
        self.canvas.sel = QRectF((img.width() - side) / 2, (img.height() - side) / 2, side, side)
        self.canvas._clamp()

    def _update_preview(self):
        r = self.canvas.sel.toAlignedRect()
        self.size_lbl.setText(f"{r.width()}×{r.height()} px" + ("  ⚠ " + tr("menor de 256 px: se verá borroso")
                                                              if r.width() < 256 else ""))
        self.slider.blockSignals(True)
        self.slider.setValue(int(self.canvas.sel.width()))
        self.slider.blockSignals(False)
        self.preview.set_bytes(_qimage_bytes(self.canvas.cropped().scaled(
            256, 256, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)))

    def _accept(self):
        self.result_bytes = normalize_icon(_qimage_bytes(self.canvas.cropped()))
        self.accept()


def is_square(data: bytes, tol: float = 0.02) -> bool:
    img = QImage.fromData(data)
    return not img.isNull() and abs(img.width() - img.height()) <= tol * max(img.width(), img.height())
