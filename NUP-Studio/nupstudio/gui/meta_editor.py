"""Panel «Imágenes» de Extraer NUP y Crear NUP: el título del juego (que se puede copiar), el icono y el banner."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QVBoxLayout, QWidget)

from .. import edicion
from ..core.icons import normalize_icon
from ..core.metaedit import AppMeta, build_id_text
from ..i18n import tr
from .cropper import CropDialog, is_square
from .art import ArtBox, image_from_file, image_from_url, source_buttons
from .widgets import IconView, card, muted


class _IconFetched(QObject):
    done = Signal(int, object)


class MetaEditor(QWidget):
    """Lo que se puede tocar del juego: el icono (va en el NUP y en la carpeta) y el banner para publicar,
    puestos a mano desde un archivo o un enlace. Si el juego no trae icono, se coge el de la eShop. El editor del
    NUP se pone solo, sin enseñarlo. Título, versión visible y Build ID salen del juego tal cual (no se editan);
    el Title ID solo aparece si no se ha podido leer."""
    changed = Signal()

    def __init__(self, settings, title: str | None = None, with_tid: bool = False):
        super().__init__()
        self.settings = settings
        self.icon_bytes: bytes | None = None
        self.title_id = ""
        self._icon_gen = 0
        self._icon_sig = _IconFetched()
        self._icon_sig.done.connect(self._eshop_icon)
        H = 136                                        # icono y banner, a la misma altura
        lay = QVBoxLayout()
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(10)
        # arriba, a todo lo ancho: el título del juego (se puede seleccionar y copiar, para buscar a mano)
        top = QHBoxLayout()
        self.h = QLabel(title or tr("Imágenes"))
        self.h.setObjectName("h2")
        self.h.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.h.setCursor(Qt.IBeamCursor)
        top.setSpacing(10)
        top.addWidget(self.h)
        self.b_copy = QPushButton(tr("Copiar"))             # justo detrás del nombre: un clic y está copiado
        self.b_copy.setToolTip(tr("Copiar el nombre del juego (para buscar sus imágenes a mano)"))
        self.b_copy.clicked.connect(self._copy_title)
        self.b_copy.setVisible(False)
        top.addWidget(self.b_copy, 0, Qt.AlignVCenter)
        top.addStretch(1)
        lay.addLayout(top)
        form = QFormLayout()
        form.setVerticalSpacing(6)
        # título, versión y Build ID: no se enseñan ni se editan, pero se guardan (los usa la página)
        self.e_title, self.e_pub, self.e_ver, self.e_bid = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self._orig_bid = ""
        if edicion.FIXED_EDITOR:                       # el editor se pone solo, sin enseñarlo
            self.e_pub.setText(edicion.FIXED_EDITOR)
        self.e_tid = None
        self.l_tid = None
        self.l_note = muted("")
        if with_tid:                                   # Crear NUP: Title ID, solo si main.npdm no lo trae
            self.e_tid = QLineEdit()
            self.e_tid.setMaxLength(16)
            self.e_tid.setPlaceholderText(tr("no se ha podido leer de main.npdm: escríbelo"))
            form.addRow(tr("Title ID"), self.e_tid)
            self.l_tid = form.labelForField(self.e_tid)
            self.e_tid.textChanged.connect(self.changed)
            self.e_tid.textChanged.connect(lambda t: self.art.set_game(t.strip(), self.e_title.text(),
                                                                       self.icon_bytes)
                                           if len(t.strip()) == 16 else None)
        lay.addLayout(form)
        row = QHBoxLayout()
        row.setSpacing(22)
        # el icono: como el banner (su nombre, la imagen, de dónde sale y los botones), a la misma altura
        icol = QVBoxLayout()
        icol.setSpacing(6)
        icol.addWidget(QLabel("<b>" + tr("Icono") + "</b>"))
        self.icon = IconView(H, accept_drops=True)
        self.icon.dropped.connect(self.set_icon_file)
        icol.addWidget(self.icon)
        self.s_icon = muted("")
        icol.addWidget(self.s_icon)
        ib, _ = source_buttons(lambda: self.set_icon_data(image_from_file(self, tr("Icono")), tr("Puesto a mano")),
                               lambda: self.set_icon_data(image_from_url(self, tr("Icono")), tr("Puesto a mano")))
        icol.addLayout(ib)
        icol.addStretch(1)
        row.addLayout(icol)
        self.art = ArtBox(settings, height=H)
        self.art.setVisible(bool(getattr(edicion, "PUBLISH", False)))     # sin pestaña de publicar, sin banner
        row.addWidget(self.art, 0, Qt.AlignTop)
        row.addStretch(1)
        lay.addLayout(row)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card(lay, tone="red"))
        self.e_pub.textChanged.connect(self.changed)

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
        self.s_icon.setText(tr("Del juego") if icon else tr("Buscando en la eShop…") if len(title_id or "") == 16
                            else tr("No trae: ponlo a mano"))
        self.title_id = title_id
        self.h.setText(title or tr("Imágenes"))
        self.b_copy.setVisible(bool(title))
        if self.e_tid is not None:
            self.e_tid.blockSignals(True)
            self.e_tid.setText(title_id or "")
            self.e_tid.blockSignals(False)
            for w in (self.e_tid, self.l_tid):
                if w is not None:
                    w.setVisible(not title_id)
        self.art.set_game(title_id or "", title or "", icon)
        self._icon_gen += 1
        if not icon and len(title_id or "") == 16:
            self._fetch_icon(title_id)

    # icono de la eShop, solo si el juego no trae el suyo (en segundo plano)
    def _fetch_icon(self, tid: str):
        import threading
        from .meta_dialog import cache_dir
        gen, cache = self._icon_gen, cache_dir()

        def run():
            try:
                from ..core.covers import eshop_icon
                data = eshop_icon(tid, cache)
            except Exception:  # noqa: BLE001
                data = None
            self._icon_sig.done.emit(gen, data)
        threading.Thread(target=run, daemon=True).start()

    def _eshop_icon(self, gen: int, data):
        if gen != self._icon_gen or self.icon_bytes:
            return
        if data:
            self._set_icon(data, tr("De la eShop"))
        else:
            self.s_icon.setText(tr("No hay: ponlo a mano"))

    def _copy_title(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.e_title.text().strip() or self.h.text())
        self.b_copy.setText(tr("Copiado"))
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, lambda: self.b_copy.setText(tr("Copiar")))

    def app_meta(self) -> AppMeta:
        """El Build ID no se edita: siempre el del NUP o el dump (build_id=None)."""
        return AppMeta(title=self.e_title.text().strip(), publisher=edicion.FIXED_EDITOR or self.e_pub.text().strip(),
                       display_version=self.e_ver.text().strip(), icon=self.icon_bytes)

    # --- icono ------------------------------------------------------------------
    def _set_icon(self, data: bytes, source: str | None = None):
        self.icon_bytes = data
        self.icon.set_bytes(data)
        if source:
            self.s_icon.setText(source)
        self.art.set_icon(data)
        self.changed.emit()

    def set_icon_data(self, data: bytes | None, source: str | None = None):
        """Una imagen como icono: si no es cuadrada, se elige qué parte (recortar)."""
        if not data:
            return
        try:
            if is_square(data):
                self._set_icon(normalize_icon(data), source)
            else:
                dlg = CropDialog(data, self)
                if dlg.exec() and dlg.result_bytes:
                    self._set_icon(dlg.result_bytes, source)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, tr("Icono no válido"), str(e))

    def set_icon_file(self, path: str):
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as e:
            QMessageBox.warning(self, tr("Icono no válido"), str(e))
            return
        self.set_icon_data(data, tr("Puesto a mano"))

    def pick_icon(self):
        self.set_icon_data(image_from_file(self, tr("Icono")), tr("Puesto a mano"))

    def missing_images(self) -> list[str]:
        """Lo que falta para convertir: el icono y (con pestaña de publicar) el banner."""
        out = [] if self.icon_bytes else [tr("el icono")]
        if getattr(edicion, "PUBLISH", False) and not self.art.has_banner:
            out.append(tr("el banner"))
        return out
