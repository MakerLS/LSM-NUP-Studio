"""Diálogo «Buscar metadatos»: Nintendo -> otras fuentes -> enlace manual, con recorte de icono."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QSplitter, QVBoxLayout, QWidget)

from ..core.icons import normalize_icon
from ..i18n import tr
from ..core.metasearch import Candidate, fetch_image, search_all
from .cropper import CropDialog, is_square
from .widgets import IconView, app_dir, card, muted, run_async


def cache_dir() -> str:
    d = os.path.join(app_dir(), "cache")      # portátil: dentro de la carpeta del programa
    os.makedirs(d, exist_ok=True)
    return d


class ImageTile(QFrame):
    """Miniatura descargable con botones «Usar como icono» y «Recortar…»."""

    def __init__(self, label: str, url: str, dialog: "MetaSearchDialog"):
        super().__init__()
        self.setObjectName("card")
        self.url, self.dlg, self.data = url, dialog, None
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        self.view = QLabel(tr("cargando…"))
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setFixedSize(220, 140)
        self.info = muted(label, wrap=False)
        v.addWidget(self.view)
        v.addWidget(self.info)
        row = QHBoxLayout()
        self.b_use = QPushButton(tr("Usar como icono"))
        self.b_crop = QPushButton(tr("Recortar…"))
        for b in (self.b_use, self.b_crop):
            b.setEnabled(False)
            row.addWidget(b)
        v.addLayout(row)
        self.b_use.clicked.connect(lambda: self.dlg.use_image(self.data, crop=False))
        self.b_crop.clicked.connect(lambda: self.dlg.use_image(self.data, crop=True))
        self.label = label
        run_async(lambda: fetch_image(url), self._loaded, self._failed)

    def _loaded(self, data: bytes):
        from PySide6.QtGui import QPixmap
        self.data = data
        pm = QPixmap()
        pm.loadFromData(data)
        self.view.setPixmap(pm.scaled(self.view.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        sq = is_square(data)
        self.info.setText(f"{self.label} · {pm.width()}×{pm.height()}" + (" · " + tr("cuadrada") if sq else ""))
        self.b_use.setEnabled(True)
        self.b_use.setText(tr("Usar como icono") if sq else tr("Usar (centro)"))
        self.b_crop.setEnabled(True)

    def _failed(self, msg: str):
        self.view.setText(tr("No se pudo descargar"))
        self.info.setText(f"{self.label}: {msg[:60]}")


class MetaSearchDialog(QDialog):
    """Al aceptar: self.title, self.publisher, self.icon (bytes JPEG 256) o None."""

    def __init__(self, parent, settings, title_id: str, name: str, current_icon: bytes | None = None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(tr("Buscar metadatos"))
        self.resize(1100, 720)
        self.title = self.publisher = None
        self.icon: bytes | None = None
        self.current: Candidate | None = None

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.e_tid = QLineEdit(title_id)
        self.e_tid.setPlaceholderText(tr("Title ID (16 hex)"))
        self.e_tid.setMinimumWidth(170)
        self.e_tid.setMaximumWidth(200)
        self.e_name = QLineEdit(name)
        self.e_name.setPlaceholderText(tr("Nombre del juego"))
        self.b_search = QPushButton(tr("Buscar"))
        self.b_search.setObjectName("primary")
        self.b_search.clicked.connect(lambda: self.search(False))
        self.b_more = QPushButton(tr("Buscar también en otras fuentes"))
        self.b_more.clicked.connect(lambda: self.search(True))
        top.addWidget(QLabel(tr("Title ID")))
        top.addWidget(self.e_tid)
        top.addWidget(QLabel(tr("Nombre")))
        top.addWidget(self.e_name, 1)
        top.addWidget(self.b_search)
        top.addWidget(self.b_more)
        root.addLayout(top)
        self.status = muted(tr("Orden: 1) dump  →  2) Nintendo eShop (por Title ID y por nombre)  →  "
                               "3) otras fuentes (titledb, SteamGridDB) si Nintendo no lo tiene  →  4) enlace manual."))
        root.addWidget(self.status)

        split = QSplitter(Qt.Horizontal)
        self.results = QListWidget()
        self.results.currentRowChanged.connect(self._select)
        split.addWidget(self.results)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)
        g = QGridLayout()
        self.c_title = QCheckBox(tr("Título"))
        self.c_pub = QCheckBox(tr("Editor"))
        self.l_title, self.l_pub, self.l_extra = QLabel("—"), QLabel("—"), muted("")
        for lb in (self.l_title, self.l_pub):
            lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lb.setWordWrap(True)
        g.addWidget(self.c_title, 0, 0)
        g.addWidget(self.l_title, 0, 1)
        g.addWidget(self.c_pub, 1, 0)
        g.addWidget(self.l_pub, 1, 1)
        g.addWidget(self.l_extra, 2, 1)
        g.setColumnStretch(1, 1)
        rv.addWidget(card(g, tone="gold"))
        rv.addWidget(QLabel(tr("Imágenes encontradas")))
        self.tiles_area = QScrollArea()
        self.tiles_area.setWidgetResizable(True)
        self.tiles_area.setObjectName("framed")
        self.tiles_host = QWidget()
        self.tiles = QGridLayout(self.tiles_host)
        self.tiles.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.tiles_area.setWidget(self.tiles_host)
        rv.addWidget(self.tiles_area, 1)
        split.addWidget(right)
        split.setSizes([340, 760])
        root.addWidget(split, 1)

        # enlace manual / archivo + icono elegido
        bottom = QHBoxLayout()
        man = QVBoxLayout()
        man.addWidget(QLabel(tr("¿No aparece? Enlace manual a una imagen (icono, banner, captura…)")))
        mrow = QHBoxLayout()
        self.e_url = QLineEdit()
        self.e_url.setPlaceholderText("https://…/imagen.jpg")
        b_url = QPushButton(tr("Cargar enlace"))
        b_url.clicked.connect(self.load_url)
        b_file = QPushButton(tr("Desde archivo…"))
        b_file.clicked.connect(self.load_file)
        mrow.addWidget(self.e_url, 1)
        mrow.addWidget(b_url)
        mrow.addWidget(b_file)
        man.addLayout(mrow)
        man.addWidget(muted(tr("Si la imagen no es cuadrada se abre el recortador para elegir la parte del icono.")))
        bottom.addLayout(man, 1)
        iv = QVBoxLayout()
        iv.addWidget(QLabel(tr("Icono elegido")))
        self.icon_view = IconView(110)
        self.icon_view.set_bytes(current_icon)
        iv.addWidget(self.icon_view)
        bottom.addLayout(iv)
        root.addLayout(bottom)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Aplicar"))
        bb.button(QDialogButtonBox.Ok).setObjectName("primary")
        bb.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        bb.accepted.connect(self._apply)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)
        if title_id or name:
            self.search(False)

    # --- búsqueda --------------------------------------------------------------
    def search(self, others: bool):
        tid, name = self.e_tid.text().strip(), self.e_name.text().strip()
        if not (tid or name):
            return
        self.b_search.setEnabled(False)
        self.b_more.setEnabled(False)
        self.status.setText(tr("Buscando…"))
        s = self.settings
        kw = dict(country=s.value("eshop_country", "ES"), lang=s.value("eshop_lang", "es"),
                  cache_dir=cache_dir(), sgdb_key=s.value("sgdb_key", ""), force_others=others,
                  titledb_region=s.value("titledb_region", "ES.es"))
        run_async(lambda: search_all(tid, name, **kw), self._results, self._error)

    def _error(self, msg: str):
        self.b_search.setEnabled(True)
        self.b_more.setEnabled(True)
        self.status.setText("⚠ " + tr("Error: {error}", error=msg))

    def _results(self, res):
        self.b_search.setEnabled(True)
        self.b_more.setEnabled(True)
        self.results.clear()
        self.cands = res.candidates
        for c in res.candidates:
            mark = "✓ ID" if c.exact else tr("nombre")
            text = f"[{c.source} · {mark}]  {c.title or tr('(sin título)')}"
            sub = " · ".join(x for x in (c.publisher, c.release, c.platform) if x)
            it = QListWidgetItem(text + (f"\n      {sub}" if sub else ""))
            self.results.addItem(it)
        found = len(res.candidates)
        self.status.setText((tr("{n} resultado(s).", n=found) + " " if found else
                             tr("Sin resultados. Prueba «otras fuentes» o un enlace manual.") + " ") + "  ".join(res.notes))
        if found:
            self.results.setCurrentRow(0)

    def _select(self, row: int):
        while self.tiles.count():
            w = self.tiles.takeAt(0).widget()
            if w:
                w.deleteLater()
        if row < 0 or row >= len(self.cands):
            return
        c = self.cands[row]
        self.current = c
        self.l_title.setText(c.title or "—")
        self.l_pub.setText(c.publisher or "—")
        self.c_title.setChecked(bool(c.title) and c.exact)
        self.c_pub.setChecked(False)   # el editor por defecto es «LSM NUP Studio»; marcar solo si se quiere
        self.l_extra.setText(" · ".join(x for x in (f"NSUID {c.nsuid}" if c.nsuid else "",
                                                     c.release, c.platform) if x))
        for i, (label, url) in enumerate(c.images()[:6]):
            self.tiles.addWidget(ImageTile(label, url, self), i // 2, i % 2)
        if not c.images():
            self.tiles.addWidget(muted(tr("Este resultado no trae imágenes: usa un enlace manual.")), 0, 0)

    # --- imágenes ----------------------------------------------------------------
    def use_image(self, data: bytes | None, crop: bool):
        if not data:
            return
        try:
            if crop or not is_square(data):
                if not crop:
                    # «Usar (centro)» en imagen no cuadrada: recorte centrado directo
                    self._set_icon(normalize_icon(data))
                    return
                dlg = CropDialog(data, self)
                if dlg.exec() and dlg.result_bytes:
                    self._set_icon(dlg.result_bytes)
            else:
                self._set_icon(normalize_icon(data))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, tr("Imagen no válida"), str(e))

    def _set_icon(self, data: bytes):
        self.icon = data
        self.icon_view.set_bytes(data)

    def _open_any(self, data: bytes):
        """Enlace/archivo manual: cuadrada -> directa; si no, recortador."""
        if is_square(data):
            self._set_icon(normalize_icon(data))
        else:
            self.use_image(data, crop=True)

    def load_url(self):
        url = self.e_url.text().strip()
        if not url:
            return
        self.status.setText(tr("Descargando imagen…"))
        run_async(lambda: fetch_image(url),
                  lambda d: (self.status.setText(tr("Imagen descargada.")), self._open_any(d)),
                  lambda m: self.status.setText("⚠ " + tr("No se pudo descargar: {error}", error=m)))

    def load_file(self):
        p, _ = QFileDialog.getOpenFileName(self, tr("Imagen"), app_dir(), tr("Imágenes (*.jpg *.jpeg *.png *.webp *.bmp *.dat)"))
        if p:
            with open(p, "rb") as fh:
                self._open_any(fh.read())

    def _apply(self):
        c = self.current
        if c and self.c_title.isChecked() and c.title:
            self.title = c.title
        if c and self.c_pub.isChecked() and c.publisher:
            self.publisher = c.publisher
        self.accept()
