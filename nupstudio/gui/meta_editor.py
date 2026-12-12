"""Panel «Metadatos»: título, editor, versión visible e icono (con recorte y búsqueda)."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QVBoxLayout, QWidget)

from .. import edicion
from ..core.icons import normalize_icon
from ..core.metaedit import AppMeta, build_id_text
from ..i18n import tr
from .cropper import CropDialog, is_square
from .meta_dialog import MetaSearchDialog
from .widgets import IconView, app_dir, card, muted


class MetaEditor(QWidget):
    changed = Signal()

    def __init__(self, settings, title: str | None = None, with_tid: bool = False):
        super().__init__()
        self.settings = settings
        self.icon_bytes: bytes | None = None
        self.title_id = ""
        lay = QHBoxLayout()
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(14)
        icol = QVBoxLayout()
        self.icon = IconView(104, accept_drops=True)
        self.icon.dropped.connect(self.set_icon_file)
        icol.addWidget(self.icon)
        icol.setSpacing(6)
        row = QHBoxLayout()
        b1 = QPushButton(tr("Elegir…"))
        b1.clicked.connect(self.pick_icon)
        b2 = QPushButton(tr("Recortar…"))
        b2.setToolTip(tr("Elegir otra parte de la imagen actual como icono"))
        b2.clicked.connect(self.crop_current)
        row.addWidget(b1)
        row.addWidget(b2)
        icol.addLayout(row)
        icol.addStretch()
        lay.addLayout(icol)
        col = QVBoxLayout()
        h = QLabel(title or tr("Metadatos"))
        h.setObjectName("h2")
        col.addWidget(h)
        form = QFormLayout()
        form.setVerticalSpacing(6)
        self.e_title, self.e_pub, self.e_ver, self.e_bid = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.e_bid.setReadOnly(True)                   # solo para ver y copiar: los trucos y mods se asocian a él
        self.e_bid.setToolTip(tr("ModuleId de exefs/main. No se puede cambiar: los trucos y mods se asocian al "
                                 "Build ID. Se puede seleccionar y copiar."))
        self._orig_bid = ""
        form.addRow(tr("Título"), self.e_title)
        form.addRow(tr("Editor"), self.e_pub)
        if edicion.FIXED_EDITOR:                       # edición con editor fijo: no se puede cambiar
            self.e_pub.setText(edicion.FIXED_EDITOR)
            self.e_pub.setReadOnly(True)
            self.e_pub.setEnabled(False)
        form.addRow(tr("Versión visible"), self.e_ver)
        form.addRow(tr("Build ID"), self.e_bid)
        self.e_tid = None
        self.l_note = muted("")                        # p. ej. «control.nacp: 15 títulos por idioma»
        if with_tid:                                   # Crear NUP: el Title ID también se puede corregir
            self.e_tid = QLineEdit()
            self.e_tid.setMaxLength(16)
            self.e_tid.setPlaceholderText(tr("se lee de main.npdm"))
            form.insertRow(3, tr("Title ID"), self.e_tid)
            self.e_tid.textChanged.connect(self.changed)
            form.addRow("", self.l_note)
        col.addLayout(form)
        col.addStretch()
        bs = QPushButton("🔎 " + tr("Buscar metadatos…"))
        bs.clicked.connect(self.search)
        icol.insertWidget(icol.count() - 1, bs)
        lay.addLayout(col, 1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card(lay, tone="red"))
        for e in (self.e_title, self.e_pub, self.e_ver, self.e_bid):
            e.textChanged.connect(self.changed)

    # --- datos ------------------------------------------------------------------
    def set_values(self, title: str, publisher: str, version: str, icon: bytes | None, title_id: str = "",
                   build_id: bytes | None = None):
        self._orig_bid = build_id_text(build_id)
        self.e_bid.setText(self._orig_bid)
        self.e_bid.setCursorPosition(0)
        self.e_title.setText(title or "")
        self.e_pub.setText(edicion.FIXED_EDITOR or publisher or "")
        self.e_ver.setText(version or "")
        self.icon_bytes = icon
        self.icon.set_bytes(icon)
        self.title_id = title_id
        if self.e_tid is not None:
            self.e_tid.setText(title_id or "")

    def app_meta(self) -> AppMeta:
        """El Build ID no se edita: siempre el del NUP o el dump (build_id=None)."""
        return AppMeta(title=self.e_title.text().strip(), publisher=edicion.FIXED_EDITOR or self.e_pub.text().strip(),
                       display_version=self.e_ver.text().strip(), icon=self.icon_bytes)

    # --- icono ------------------------------------------------------------------
    def _set_icon(self, data: bytes):
        self.icon_bytes = data
        self.icon.set_bytes(data)
        self.changed.emit()

    def set_icon_file(self, path: str):
        try:
            with open(path, "rb") as fh:
                data = fh.read()
            if is_square(data):
                self._set_icon(normalize_icon(data))
            else:
                dlg = CropDialog(data, self)
                if dlg.exec() and dlg.result_bytes:
                    self._set_icon(dlg.result_bytes)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, tr("Icono no válido"), str(e))

    def pick_icon(self):
        p, _ = QFileDialog.getOpenFileName(self, tr("Icono"), app_dir(), tr("Imágenes (*.jpg *.jpeg *.png *.webp *.dat)"))
        if p:
            self.set_icon_file(p)

    def crop_current(self):
        if not self.icon_bytes:
            return self.pick_icon()
        dlg = CropDialog(self.icon_bytes, self)
        if dlg.exec() and dlg.result_bytes:
            self._set_icon(dlg.result_bytes)

    def search(self):
        tid = self.e_tid.text().strip() if self.e_tid is not None else self.title_id
        dlg = MetaSearchDialog(self, self.settings, tid, self.e_title.text().strip(), self.icon_bytes)
        if dlg.exec():
            if dlg.title:
                self.e_title.setText(dlg.title)
            if dlg.publisher and not edicion.FIXED_EDITOR:
                self.e_pub.setText(dlg.publisher)
            if dlg.icon:
                self._set_icon(dlg.icon)
