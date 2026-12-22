"""Imágenes del juego que se pueden poner a mano en Extraer NUP, Crear NUP y Convertir a NUP.

- image_from_file() / image_from_url(): una imagen de un archivo del PC o de un enlace (icono y banner), con
  sus botones directos (source_buttons); pick_image() pregunta de dónde.
- ArtBox: el banner, para publicar (solo en la edición con pestaña de publicar): el de la eShop o uno puesto a
  mano, que se guarda ya ajustado (16:9) en CARATULAS\\banner junto al programa, por Title ID.
La carátula de NX2-Flow no se toca aquí: va sola, compuesta con el icono, el nombre y el editor."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QMessageBox, QPushButton, QWidget)

from .. import log
from ..core import covers as CV
from ..i18n import tr
from .widgets import app_dir, muted


def pixmap(data: bytes | None, w: int, h: int) -> QPixmap:
    pm = QPixmap()
    if data and pm.loadFromData(data):
        return pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return QPixmap()


def image_from_file(parent, title: str) -> bytes | None:
    """Una imagen de un archivo del PC. None si se cancela o no vale."""
    try:
        path, _ = QFileDialog.getOpenFileName(parent, title, app_dir(),
                                              tr("Imágenes (*.jpg *.jpeg *.png *.webp);;Todos (*)"))
        if not path:
            return None
        with open(path, "rb") as fh:
            data = fh.read()
        CV._open(data)                                          # que sea una imagen de verdad
        return data
    except Exception as e:  # noqa: BLE001
        QMessageBox.warning(parent, title, tr("No se ha podido usar esa imagen:\n{err}", err=str(e)))
    return None


def image_from_url(parent, title: str) -> bytes | None:
    """Una imagen de un enlace. None si se cancela o no vale."""
    try:
        url, ok = QInputDialog.getText(parent, title, tr("Enlace de la imagen (https://…):"))
        if not ok or not url.strip():
            return None
        from ..core.metasearch import fetch_image
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            data = fetch_image(url)
        finally:
            QApplication.restoreOverrideCursor()
        CV._open(data)
        return data
    except Exception as e:  # noqa: BLE001
        QMessageBox.warning(parent, title, tr("No se ha podido usar esa imagen:\n{err}", err=str(e)))
    return None


def pick_image(parent, title: str) -> bytes | None:
    """Imagen elegida a mano: de un archivo del PC o de un enlace (pregunta de dónde). None si se cancela."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(tr("¿De dónde sale la imagen?"))
    f = box.addButton(tr("Archivo del PC…"), QMessageBox.AcceptRole)
    u = box.addButton(tr("Enlace…"), QMessageBox.AcceptRole)
    box.addButton(QMessageBox.Cancel)
    box.exec()
    if box.clickedButton() is f:
        return image_from_file(parent, title)
    if box.clickedButton() is u:
        return image_from_url(parent, title)
    return None


def source_buttons(on_file, on_url, extra: list | None = None) -> tuple[QHBoxLayout, list]:
    """[Archivo…] [Enlace…] (+ los que se den): de dónde poner una imagen, sin preguntar."""
    row = QHBoxLayout()
    row.setSpacing(6)
    bf = QPushButton(tr("Archivo…"))
    bf.setToolTip(tr("Una imagen de tu PC"))
    bf.clicked.connect(on_file)
    bu = QPushButton(tr("Enlace…"))
    bu.setToolTip(tr("Una imagen de internet (pega su enlace)"))
    bu.clicked.connect(on_url)
    out = [bf, bu]
    row.addWidget(bf)
    row.addWidget(bu)
    for b in extra or []:
        row.addWidget(b)
        out.append(b)
    row.addStretch(1)
    return row, out


def _on(settings, key: str) -> bool:
    return str(settings.value(key, "true")).lower() not in ("false", "0")


class _Fetched(QObject):
    done = Signal(int, object)                # generación, banner


class ArtBox(QWidget):
    """El banner del juego (por Title ID), para publicar: el de la eShop o uno puesto a mano."""
    changed = Signal()

    def __init__(self, settings, compact: bool = False, height: int | None = None):
        super().__init__()
        self.settings = settings
        self.tid = ""
        self.title = ""
        self.icon: bytes | None = None
        self.publisher = ""
        self.banner: bytes | None = None
        self._gen = 0
        self._loading = False
        self._sig = _Fetched()
        self._sig.done.connect(self._fetched)
        bh = height or (96 if compact else 120)
        bw = round(bh * 16 / 9)                                 # (los banners, 16:9: 1600×900)
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        # banner
        g.addWidget(QLabel("<b>" + tr("Banner") + "</b> " + tr("(para publicar)")), 0, 0)
        self.l_banner = QLabel()
        self.l_banner.setFixedSize(bw, bh)
        self.l_banner.setAlignment(Qt.AlignCenter)
        g.addWidget(self.l_banner, 1, 0, Qt.AlignTop)
        self.s_banner = muted("")
        self.s_banner.setWordWrap(True)
        self.s_banner.setMaximumWidth(bw + 20)
        g.addWidget(self.s_banner, 2, 0, Qt.AlignTop)
        br, self._srcs = source_buttons(lambda: self._set_banner(image_from_file(self, tr("Banner"))),
                                        lambda: self._set_banner(image_from_url(self, tr("Banner"))))
        g.addLayout(br, 3, 0)
        self.l_banner.setStyleSheet("background: rgba(127,127,127,0.12); border-radius: 6px;")
        g.setColumnStretch(1, 1)
        self.set_game("", "", None, "")

    # ------------------------------------------------------------------ datos
    def set_game(self, tid: str, title: str, icon: bytes | None, publisher: str = ""):
        """Juego nuevo: el banner de la eShop se busca aparte (sin parar la ventana)."""
        new = tid.upper() != self.tid
        self.tid, self.title, self.icon, self.publisher = tid.upper(), title, icon, publisher
        if new:
            self.banner = None
            self._gen += 1
            if self.tid and len(self.tid) == 16:
                self._fetch()
        self.refresh()

    def set_title(self, title: str):
        if title != self.title:
            self.title = title
            self.refresh()

    def set_icon(self, icon: bytes | None):
        self.icon = icon
        self.refresh()

    def _fetch(self):
        gen, tid, site = self._gen, self.tid, app_dir()
        from .meta_dialog import cache_dir
        cache = cache_dir()
        self._loading = True

        def run():
            banner = None
            try:
                banner = CV.banner_for(tid, cache, site)
            except Exception as e:  # noqa: BLE001
                log.warn("banner %s: %s", tid, e)
            self._sig.done.emit(gen, banner)
        threading.Thread(target=run, daemon=True).start()

    def _fetched(self, gen, banner):
        if gen != self._gen:
            return                                              # ya se ha cargado otro juego
        self._loading = False
        if not os.path.isfile(CV.manual_path(app_dir(), self.tid, "banner")):
            self.banner = banner
        self.refresh()

    # ------------------------------------------------------------------ vista
    def refresh(self):
        on = bool(self.tid)
        site = app_dir()
        for b in self._srcs[:2]:
            b.setEnabled(on)
        mine_b = on and os.path.isfile(CV.manual_path(site, self.tid, "banner"))
        if mine_b:
            self.banner = CV._readf(CV.manual_path(site, self.tid, "banner"))
        self.l_banner.setPixmap(pixmap(self.banner, self.l_banner.width(), self.l_banner.height()))
        if not self.banner:
            self.l_banner.setText(tr("Buscando…") if self._loading else tr("sin banner"))
        self.s_banner.setText("" if not on else tr("Puesto a mano") if mine_b else tr("De la eShop") if self.banner
                              else "" if self._loading else tr("No hay: ponlo a mano si quieres"))

    # ------------------------------------------------------------------ a mano
    def _done(self):
        self.refresh()
        self.s_banner.setText(self.s_banner.text() + " · " + tr("guardado en CARATULAS"))
        self.changed.emit()

    def _set_banner(self, data: bytes | None):
        if data is not None and self.tid:
            self.banner = CV.save_manual(app_dir(), self.tid, "banner", data)
            self._done()

    @property
    def has_banner(self) -> bool:
        """¿Hay banner para este juego (el de la eShop o uno puesto a mano)?"""
        return bool(self.banner)
