"""Pestaña «Convertir a NUP» (SWITCH 1): NSP / NSZ / XCI / XCZ -> NUP, con las claves de KEYS\\prod.keys.

Sueltas los archivos (o una carpeta); se agrupan por juego (base + la actualización más alta + sus DLC) y
cada juego se descifra a una carpeta RAW temporal que se empaqueta con el proceso de siempre (TUNEADOS y
SALIDA, con las opciones de salida de abajo). Los archivos originales no se tocan."""
from __future__ import annotations

import os
import shutil

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ... import edicion, log
from ...core import format as F
from ...core.meta import parse_nacp
from ...core.naming import auto_version, default_publisher, nup_filename
from ...core.nx1 import keys as K
from ...core.nx1.convert import scan, set_publisher, to_raw
from ...core.sources import discover
from ...core.writer import Cancelled
from ...i18n import N_, tr
from ...core.icons import normalize_icon
from ..art import ArtBox, image_from_file, image_from_url, source_buttons
from ..cropper import CropDialog, is_square
from ..widgets import recommended_lines, DropZone, IconView, JobBar, OutputRow, app_dir, card, muted
from .pack import covers_dir, pack_job, publish_summary

WORK = "_convertir"
FILTER = N_("Juegos de Switch (*.nsp *.nsz *.xci *.xcz);;Todos (*)")


def work_dir(site: str, *parts: str) -> str:
    return os.path.join(site, WORK, *parts)


def eshop_name(tid: str) -> str:
    """Nombre en la eShop por el Title ID (europea y, si no lo tiene, la de América)."""
    from ...core.metasearch import nintendo_by_title_id
    return next((c.title for c in nintendo_by_title_id(tid, "ES", "es") if c.title), "")


def scan_job(site: str, paths: list[str], progress=None, cancelled=None, lookup=eshop_name,
             cache: str | None = None):
    """Lee los juegos. Con caché (y pestaña de publicar), además deja listo el banner de la eShop para la
    vista previa."""
    keys = K.load(site)
    try:
        games, warns = scan(paths, keys, work_dir(site, "_leer"), progress, cancelled, lookup)
    finally:
        shutil.rmtree(work_dir(site, "_leer"), ignore_errors=True)
    if cache:                                   # sin icono en el juego: el de la eShop
        from ...core import covers as CV
        for g in games:
            if g.ok and not g.icon:
                try:
                    g.icon = CV.eshop_icon(g.tid, cache)
                    if g.icon:
                        log.info("icono %s: de la eShop (el juego no trae)", g.tid)
                except Exception as e:  # noqa: BLE001
                    log.warn("icono %s: %s", g.tid, e)
    if cache and getattr(edicion, "PUBLISH", False):
        from ...core import covers as CV
        ok = [g for g in games if g.ok]
        for i, g in enumerate(ok):
            if cancelled and cancelled():
                raise Cancelled()
            if progress:
                progress((i, len(ok), g.tid, tr("Buscando banner")))
            try:
                CV.banner_for(g.tid, cache, site)
            except Exception as e:  # noqa: BLE001
                log.warn("banner %s: %s", g.tid, e)
    return games, warns


def convert_job(site: str, games: list, choice: dict, progress=None, cancelled=None,
                covers: str | None = None) -> list[tuple]:
    """Cada juego: carpeta RAW temporal -> NUP (TUNEADOS y SALIDA) -> fuera lo temporal.
    [(juego, PublishResult o None, error o None)]."""
    keys = K.load(site)
    out = []
    for g in games:
        if cancelled and cancelled():
            raise Cancelled()
        tmp = work_dir(site, g.tid)
        log.info("convert: %s «%s» empieza (%s)", g.tid, g.title, ", ".join(g.files))
        try:
            editor = edicion.FIXED_EDITOR or default_publisher()
            if g.nacp:                                   # el editor, también dentro del juego (control.nacp)
                g.nacp = set_publisher(g.nacp, editor)
            raw = to_raw(g, keys, os.path.join(tmp, g.tid), os.path.join(tmp, "_nca"), progress, cancelled)
            pkgs = discover(raw)
            info = parse_nacp(g.nacp) if g.nacp and not getattr(g, "renamed", False) else {"titles": {}}
            from ...core.metaedit import AppMeta
            app = AppMeta(title=g.title or g.tid, publisher=editor,
                          display_version=auto_version(pkgs), icon=g.icon, nacp=g.nacp,
                          titles=dict(info.get("titles") or {}))
            nup = os.path.join(tmp, nup_filename(app.title, app.display_version, "raw"))
            pr = pack_job(raw, nup, app, False, None, False, "single", g.tid, None, site, choice["fat32"], True,
                          choice["want_nup"], choice["want_folder"], choice["formats"], choice["folders"],
                          progress, cancelled, covers_dir=covers)
            out.append((g, pr, None))
            log.info("convert: %s hecho: %s", g.tid, [os.path.basename(p[0]) for _t, p in pr.final_nups])
        except Cancelled:
            log.info("convert: %s cancelado", g.tid)
            raise
        except Exception as e:  # noqa: BLE001
            log.error("convert: %s falló: %s", g.tid, e, exc=e)
            out.append((g, None, str(e)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    try:
        os.rmdir(work_dir(site))
    except OSError:
        pass
    return out


def contents_text(g) -> str:
    parts = [tr("Base") if g.base else ""]
    if g.patch:
        parts.append(tr("Actualización {v}", v=F.version_text(g.patch.version)))
    if g.addons:
        parts.append(tr("{n} DLC", n=len(g.addons)))
    return " + ".join(p for p in parts if p) or "—"


class ArtPanel(QFrame):
    """El juego elegido en la lista: su icono (va en el NUP y en la carpeta) y su banner para publicar, que se
    pueden poner a mano desde un archivo o un enlace."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.g = None
        self.setObjectName("card")
        self.setFixedWidth(300)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        self.name = QLineEdit()                         # el nombre: se puede cambiar aquí o con doble clic en la lista
        self.name.setObjectName("title_edit")
        self.name.setStyleSheet("QLineEdit#title_edit { font-size: 12pt; font-weight: 600; }")
        self.name.setToolTip(tr("El nombre del juego: se usa en el .nup, las carpetas, el info.txt y el título "
                                "que enseñan los lanzadores. El control.nacp del juego no se toca."))
        self.name.textEdited.connect(self._renamed)
        v.addWidget(self.name)
        self.b_reset = QPushButton(tr("Restaurar"))
        self.b_reset.setToolTip(tr("Volver al nombre del juego"))
        self.b_reset.clicked.connect(self._restore)
        self.b_reset.setVisible(False)
        v.addWidget(self.b_reset, 0, Qt.AlignLeft)
        v.addWidget(QLabel("<b>" + tr("Icono") + "</b>"))
        self.icon = IconView(104, accept_drops=True)
        self.icon.dropped.connect(self._icon_file)
        v.addWidget(self.icon)
        row, btns = source_buttons(lambda: self._use(image_from_file(self, tr("Icono"))),
                                   lambda: self._use(image_from_url(self, tr("Icono"))))
        self.b_src = btns[:2]
        v.addLayout(row)
        v.addSpacing(6)
        self.box = ArtBox(page.settings, compact=True)
        self.box.setVisible(bool(getattr(edicion, "PUBLISH", False)))      # sin pestaña de publicar, sin banner
        v.addWidget(self.box)
        v.addStretch(1)
        self.show_game(None)

    def show_game(self, g):
        self.g = g
        for b in self.b_src:
            b.setEnabled(g is not None)
        self.name.setEnabled(g is not None)
        if g is None:
            self.name.setText(tr("Elige un juego de la lista"))
            self.b_reset.setVisible(False)
            self.icon.set_bytes(None)
            self.box.set_game("", "", None)
            return
        title = self.page.current_title(g)
        self.name.setText(title)
        self.name.setCursorPosition(0)
        self.b_reset.setVisible(title != (g.title or g.tid))
        self.icon.set_bytes(g.icon)
        self.box.set_game(g.tid, title, g.icon, g.publisher or "")

    def _renamed(self, text: str):
        if self.g:
            self.page.rename(self.g, text.strip())
            self.b_reset.setVisible(self.page.current_title(self.g) != (self.g.title or self.g.tid))
            self.box.set_game(self.g.tid, self.page.current_title(self.g), self.g.icon, self.g.publisher or "")

    def _restore(self):
        if self.g:
            self.page.rename(self.g, self.g.title or self.g.tid)
            self.show_game(self.g)

    # icono a mano: se guarda en el juego (va al NUP, a la carpeta y a la carátula compuesta)
    def _set_icon(self, data: bytes):
        if not self.g:
            return
        self.g.icon = data
        self.icon.set_bytes(data)
        self.page.icon_changed(self.g)

    def _use(self, data: bytes | None):
        if not data:
            return
        try:
            if is_square(data):
                self._set_icon(normalize_icon(data))
            else:
                dlg = CropDialog(data, self)
                if dlg.exec() and dlg.result_bytes:
                    self._set_icon(dlg.result_bytes)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, tr("Icono no válido"), str(e))

    def _pick_icon(self):
        self._use(image_from_file(self, tr("Icono")))

    def _icon_file(self, path: str):
        try:
            with open(path, "rb") as fh:
                self._use(fh.read())
        except OSError as e:
            QMessageBox.warning(self, tr("Icono no válido"), str(e))

class ConvertPage(QWidget):
    def __init__(self, jobs: JobBar, settings):
        super().__init__()
        self.jobs, self.settings = jobs, settings
        self.games: list = []
        self._paths: list[str] = []               # lo elegido hasta ahora (cada elección se suma)
        self._items: dict[str, QTreeWidgetItem] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        head = QHBoxLayout()
        t = QLabel(tr("Convertir a NUP"))
        t.setObjectName("h1")
        head.addWidget(t)
        head.addStretch(1)
        self.more = QWidget()                     # con juegos ya en la lista: abrir otros
        ml = QHBoxLayout(self.more)
        ml.setContentsMargins(0, 0, 0, 0)
        b = QPushButton(tr("Elegir archivos…"))
        b.clicked.connect(lambda: self.drop.mousePressEvent(None))
        ml.addWidget(b)
        b = QPushButton(tr("Elegir carpeta…"))
        b.clicked.connect(lambda: self.drop_dir.mousePressEvent(None))
        ml.addWidget(b)
        b = QPushButton(tr("Vaciar lista"))
        b.clicked.connect(self.clear_list)
        ml.addWidget(b)
        self.more.hide()
        head.addWidget(self.more)
        root.addLayout(head)

        # claves
        kl = QHBoxLayout()
        kl.setContentsMargins(12, 8, 12, 8)
        self.keys_lbl = QLabel()
        self.keys_lbl.setWordWrap(True)
        kl.addWidget(self.keys_lbl, 1)
        b = QPushButton(tr("Abrir carpeta KEYS"))
        b.clicked.connect(self._open_keys)
        kl.addWidget(b)
        root.addWidget(card(kl))

        # dos mitades: archivos | carpeta (se puede soltar cualquiera de las dos cosas en cualquiera)
        self.drops = QWidget()
        dl = QHBoxLayout(self.drops)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(10)
        self.drop = DropZone(tr("Suelta aquí tus NSP, NSZ, XCI o XCZ"), tr("o haz clic para elegirlos"),
                             mode="file", file_filter=tr(FILTER))
        self.drop_dir = DropZone(tr("Suelta aquí una carpeta con juegos"),
                                 tr("o haz clic para elegirla · base, actualización y DLC juntos"),
                                 mode="dir", dir_title=tr("Elige la carpeta con los juegos"))
        for z in (self.drop, self.drop_dir):
            z.picked.connect(self.load)
            dl.addWidget(z, 1)
        root.addWidget(self.drops, 1)

        # lista de juegos
        self.view = QWidget()
        self.view.hide()
        vl = QVBoxLayout(self.view)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(10)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Juego"), tr("Title ID"), tr("Contenido"), tr("Estado")])
        self.tree.setRootIsDecorated(False)
        self.tree.setIconSize(QSize(40, 40))
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in (1, 2, 3):
            hdr.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.tree.itemChanged.connect(self._changed)
        self.tree.setEditTriggers(QTreeWidget.DoubleClicked | QTreeWidget.EditKeyPressed)
        mid = QHBoxLayout()
        mid.addWidget(self.tree, 1)
        self.art = ArtPanel(self)
        mid.addWidget(self.art)
        vl.addLayout(mid, 1)
        self.tree.currentItemChanged.connect(lambda *_: self.art.show_game(self._current()))
        self.notes = muted("")
        vl.addWidget(self.notes)
        vl.addWidget(recommended_lines())
        bottom = QHBoxLayout()
        self.out = OutputRow()
        self.out.changed.connect(self._gate)
        bottom.addWidget(self.out)
        bottom.addStretch(1)
        self.go = QPushButton(tr("CONVERTIR"))
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.start)
        bottom.addWidget(self.go)
        vl.addLayout(bottom)
        root.addWidget(self.view, 1)

        self.jobs.busy_changed.connect(lambda _b: self._gate())
        self._keys_sig = None
        self._keys_timer = QTimer(self)          # vigila KEYS/ mientras la pestaña está a la vista: sin botón
        self._keys_timer.setInterval(1500)
        self._keys_timer.timeout.connect(self._watch_keys)
        self._keys()

    # -------------------------------------------------------------------- claves
    def _watch_keys(self):
        if K.signature(app_dir()) != self._keys_sig:
            self._keys()
            self._gate()

    def _keys(self) -> bool:
        self._keys_sig = K.signature(app_dir())
        ok, msg = K.status(app_dir())
        self.keys_lbl.setText(("🔑  " if ok else "⚠  ") + msg)
        self.keys_lbl.setStyleSheet("" if ok else "color: #e0620d; font-weight: 600;")
        return ok

    def _open_keys(self):
        d = K.keys_dir(app_dir())
        os.makedirs(d, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def showEvent(self, e):  # noqa: N802
        self._keys()
        self._gate()
        self._keys_timer.start()
        super().showEvent(e)

    def hideEvent(self, e):  # noqa: N802
        self._keys_timer.stop()
        super().hideEvent(e)

    # -------------------------------------------------------------------- cargar
    def load(self, paths: list[str]):
        if self.jobs.busy:
            QMessageBox.information(self, tr("Ocupado"), tr("Espera a que termine la operación en curso."))
            return
        if not self._keys():
            QMessageBox.warning(self, tr("Sin claves"), self.keys_lbl.text().lstrip("⚠ "))
            return

        # se suma a lo que ya había (y se lee todo junto: la base, su actualización y sus DLC pueden venir de
        # elecciones distintas)
        norm = {os.path.normcase(os.path.abspath(p)) for p in self._paths}
        every = self._paths + [p for p in paths if os.path.normcase(os.path.abspath(p)) not in norm]
        if every == self._paths and self.games:
            return

        def done(res):
            games, warns = res
            self._paths = every
            self._show(games, warns)
        from ..meta_dialog import cache_dir
        self.jobs.run(N_("Leyendo juegos"), scan_job, app_dir(), list(every), cache=cache_dir(),
                      label=tr("Leer juegos"),
                      on_done=done, on_error=lambda m: QMessageBox.critical(self, tr("Error al leer"), m))

    def clear_list(self) -> None:
        if self.jobs.busy:
            return
        self._paths, self.games = [], []
        self.tree.clear()
        self._items.clear()
        self.art.show_game(None)
        self.view.hide()
        self.more.hide()
        self.drops.show()
        self.out.reset()
        self._gate()

    def _show(self, games, warns):
        # lo que ya se había cambiado en los juegos que siguen en la lista: nombre, icono y si va marcado
        before = {}
        for g in self.games:
            it = self._items.get(g.tid)
            if it is not None:
                before[g.tid] = (it.text(0).strip(), g.icon, it.checkState(0))
        first_load = not self.games
        self.games = games
        self.tree.blockSignals(True)
        self.tree.clear()
        self._items.clear()
        for g in games:
            how = {"eshop": tr("nombre de la eShop"), "file": tr("nombre sacado del archivo"),
                   "tid": tr("sin nombre: ponlo con doble clic")}.get(g.title_from, "")
            state = ("✔ " + tr("Listo") + ("  · " + how if how else "") if g.ok else "✖ " + "; ".join(g.problems))
            it = QTreeWidgetItem([g.title or g.tid, g.tid, contents_text(g), state])
            it.setData(0, Qt.UserRole, g.tid)
            if g.icon:
                pm = QPixmap()
                if pm.loadFromData(g.icon):
                    it.setIcon(0, QIcon(pm.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            tip = "\n".join(g.files + g.skipped)
            for c in range(4):
                it.setToolTip(c, tip)
            it.setToolTip(0, tr("Doble clic para cambiar el nombre") + "\n\n" + tip)
            if g.ok:
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
                it.setCheckState(0, Qt.Checked)
                if g.tid in before:                     # (ya estaba: como lo dejaste)
                    name, icon, check = before[g.tid]
                    if name:
                        it.setText(0, name)
                    if icon:
                        g.icon = icon
                        pm = QPixmap()
                        if pm.loadFromData(icon):
                            it.setIcon(0, QIcon(pm.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
                    it.setCheckState(0, check)
            else:
                it.setFlags(it.flags() & ~Qt.ItemIsUserCheckable)
                it.setForeground(3, QColor("#e0620d"))
            self.tree.addTopLevelItem(it)
            self._items[g.tid] = it
        self.tree.blockSignals(False)
        extra = [s for g in games for s in g.skipped] + list(warns)
        self.notes.setText("\n".join(extra[:8]) + ("\n…" if len(extra) > 8 else ""))
        self.notes.setVisible(bool(extra))
        first = next((it for tid, it in self._items.items() if any(g.tid == tid and g.ok for g in games)), None)
        if first:
            self.tree.setCurrentItem(first)
        self.art.show_game(self._current())
        if first_load:                                  # (al sumar, las opciones de salida no se tocan)
            self.out.reset()
        self.drops.hide()
        self.more.show()
        self.view.show()
        if not games:
            QMessageBox.warning(self, tr("Convertir a NUP"), tr("No se ha encontrado ningún juego.") +
                                ("\n\n" + "\n".join(warns[:10]) if warns else ""))
        self._gate()

    def _current(self):
        it = self.tree.currentItem()
        tid = it.data(0, Qt.UserRole) if it else None
        return next((g for g in self.games if g.tid == tid and g.ok), None)

    def rename(self, g, name: str) -> None:
        """El nombre escrito en el panel, a la lista (vacío: se queda el del juego)."""
        it = self._items.get(g.tid)
        if it is not None:
            self.tree.blockSignals(True)
            it.setText(0, name or g.title or g.tid)
            self.tree.blockSignals(False)

    def current_title(self, g) -> str:
        it = self._items.get(g.tid)
        return (it.text(0).strip() if it else "") or g.title or g.tid

    def icon_changed(self, g):
        it = self._items.get(g.tid)
        if it:
            pm = QPixmap()
            if g.icon and pm.loadFromData(g.icon):
                it.setIcon(0, QIcon(pm.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def _changed(self, it, col):
        self._gate()
        if col == 0 and self.art.g and it.data(0, Qt.UserRole) == self.art.g.tid:
            self.art.show_game(self.art.g)                     # nombre cambiado: la compuesta lo lleva

    def _selected(self) -> list:
        sel = {tid for tid, it in self._items.items() if it.checkState(0) == Qt.Checked}
        return [g for g in self.games if g.ok and g.tid in sel]

    def _gate(self):
        on = not self.jobs.busy
        self.out.setEnabled(on)
        self.go.setEnabled(on and bool(self._selected()) and self.out.anything())

    # -------------------------------------------------------------------- convertir
    def _images_ok(self, games) -> bool:
        """Cada juego, con icono y (con pestaña de publicar) banner; si falta algo, se avisa y no se empieza."""
        from ...core.covers import has_banner
        from ..meta_dialog import cache_dir
        site, cache = app_dir(), cache_dir()
        lines = []
        for g in games:
            miss = [] if g.icon else [tr("el icono")]
            if getattr(edicion, "PUBLISH", False) and not has_banner(g.tid, cache, site):
                miss.append(tr("el banner"))
            if miss:
                lines.append("· " + tr("{game}: falta {what}", game=self.current_title(g) or g.tid,
                                       what=tr(" y ").join(miss)))
        if lines:
            QMessageBox.warning(self, tr("Faltan imágenes"),
                                tr("Antes de convertir, cada juego tiene que tener sus imágenes:") + "\n\n" +
                                "\n".join(lines) + "\n\n" +
                                tr("Elige el juego en la lista y ponlas con «Archivo…» o «Enlace…»."))
            return False
        return True

    def start(self):
        games = self._selected()
        if not games or not self._keys():
            return
        if not self._images_ok(games):
            return
        for g in games:                              # nombre cambiado a mano en la lista
            new = self._items[g.tid].text(0).strip()
            if new and new != g.title:
                g.title, g.renamed = new, True

        def done(results):
            lines = []
            for g, pr, err in results:
                if err:
                    lines.append(f"✖ {g.title or g.tid}\n   {err}")
                    it = self._items.get(g.tid)
                    if it:
                        it.setText(3, "✖ " + err)
                        it.setForeground(3, QColor("#e0620d"))
                        it.setToolTip(3, err)
                else:
                    lines.append(f"✔ {g.title or g.tid}")
                    lines += ["   " + x for x in publish_summary(pr, g.tid) if x]
                    it = self._items.get(g.tid)
                    if it:
                        it.setText(3, "✔ " + tr("Convertido"))
            (QMessageBox.information if all(not r[2] for r in results) else QMessageBox.warning)(
                self, tr("Convertir a NUP"), "\n".join(lines) + "\n\n" + tr("(los archivos originales no se han tocado)"))
        self.jobs.run(N_("Convirtiendo a NUP"), convert_job, app_dir(), games, self.out.choice(),
                      covers=covers_dir(self.settings), label=tr("Convertir a NUP"), on_done=done,
                      on_error=lambda m: QMessageBox.critical(self, tr("Error al convertir"), m))
