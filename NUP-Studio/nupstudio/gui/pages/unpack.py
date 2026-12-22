"""Pestaña «Desempaquetar»: inspeccionar, verificar y extraer contenedores NUP."""
from __future__ import annotations

import os
import shutil

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from ...core import format as F
from ...core.meta import best_title
from ...core.metaedit import app_meta_from_nup, build_id_text
from ...core.naming import auto_version, default_publisher
from ..meta_editor import MetaEditor
from ..publish_preview import PublishPreview
from ...core.ops import extract, plan_extract, verify
from ...core.archive import bundle_name
from ...core.pipeline import NO_BASE_MSG, clear_title, has_base, publish_from_raw_folder, wipe_previous
from .pack import publish_summary
from ...core.reader import NupReader
from ...core.writer import phased
from ...i18n import N_, tr
from ..widgets import (CopyField, DropZone, IconView, JobBar, OutputRow, app_dir, card, fmt_size, muted,
                       recommended_lines)

VERIFY_FIRST = N_("Primero verifica el NUP (botón «Verificar integridad»): hasta que la verificación "
                   "salga bien no se puede extraer ni preparar nada.")
CODEC_NAME = {0: "RAW", 1: "Zstd", 2: "LZ4B"}
CODEC_CHIP = {0: ("rgba(241,191,0,0.20)", "#f1bf00"),      # RAW  → gualda
              1: ("rgba(198,11,30,0.28)", "#ff6b70"),      # Zstd → rojo
              2: ("rgba(224,98,13,0.28)", "#ff9a52")}      # LZ4B → naranja
CODEC_CHIP_LIGHT_FG = {0: "#7a5c00", 1: "#a00818", 2: "#a84400"}   # tema claro: texto más oscuro
ROLE_FILE = Qt.UserRole + 1
ROLE_PKG = Qt.UserRole + 2


class UnpackPage(QWidget):

    def __init__(self, jobs: JobBar, settings):
        super().__init__()
        self.jobs, self.settings = jobs, settings
        self.reader: NupReader | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # ── Cabecera ────────────────────────────────────────────────────────────
        head = QHBoxLayout()
        t = QLabel(tr("Extraer NUP"))
        t.setObjectName("h1")
        head.addWidget(t)
        head.addSpacing(16)
        head.addStretch(1)
        self.open_btn = QPushButton(tr("Abrir otro…"))
        self.open_btn.clicked.connect(lambda: self.drop.mousePressEvent(None))
        self.open_btn.hide()
        head.addWidget(self.open_btn)
        root.addLayout(head)

        self.drop = DropZone(tr("Suelta aquí un archivo .nup"),
                             tr("o haz clic para buscarlo · admite NUP en partes (FAT32)"))
        self.drop.picked.connect(lambda ps: self.open(ps[0]))
        root.addWidget(self.drop, 1)

        # ── Vista del contenedor ────────────────────────────────────────────────
        #   arriba:  [ info del NUP ]              [ edición de metadatos ]
        #   abajo:   [ contenido del NUP (árbol) ] [ salida ]
        self.scroll = QWidget()          # (nombre histórico: contenedor de la vista)
        self.scroll.hide()
        grid_v = QGridLayout(self.scroll)
        grid_v.setContentsMargins(0, 0, 0, 0)
        grid_v.setHorizontalSpacing(12)
        grid_v.setVerticalSpacing(10)
        grid_v.setColumnStretch(0, 11)
        grid_v.setColumnStretch(1, 10)
        grid_v.setRowStretch(1, 1)
        root.addWidget(self.scroll, 1)
        self.view = self.scroll

        # arriba-izquierda: lo que se lee del NUP
        info = QHBoxLayout()
        info.setContentsMargins(12, 12, 12, 12)
        info.setSpacing(14)
        self.icon = IconView(112)
        info.addWidget(self.icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        h = QLabel(tr("Información del NUP"))
        h.setObjectName("h2")
        col.addWidget(h)
        self.title = QLabel("—")
        self.title.setStyleSheet("font-size: 14pt; font-weight: 700;")
        self.title.setWordWrap(True)
        self.subtitle = muted("")
        col.addWidget(self.title)
        col.addWidget(self.subtitle)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(2)
        self.f_tid, self.f_ver, self.f_bid, self.f_size = (CopyField(tr("Title ID")), CopyField(tr("Versión")),
                                                           CopyField(tr("Build ID")), CopyField(tr("Tamaño")))
        for i, f in enumerate((self.f_tid, self.f_ver, self.f_bid, self.f_size)):
            grid.addWidget(f, i, 0)              # un dato por fila: nunca se cortan
        col.addLayout(grid)
        self.codecs = QHBoxLayout()
        col.addLayout(self.codecs)
        col.addStretch()
        vrow = QHBoxLayout()                 # verificar va con la ficha del NUP (obligatorio)
        self.l_verify = QLabel("")
        self.l_verify.setWordWrap(False)
        vrow.addWidget(self.l_verify, 1)
        self.b_verify = QPushButton(tr("Verificar integridad (SHA-256)"))
        self.b_verify.setToolTip(tr("Lee todo el NUP y comprueba el SHA-256 de cada archivo."))
        self.b_verify.clicked.connect(self.do_verify)
        self.b_verify.setObjectName("gold")
        vrow.addWidget(self.b_verify)
        col.addLayout(vrow)
        info.addLayout(col, 1)
        grid_v.addWidget(card(info, tone="gold"), 0, 0)

        # arriba-derecha: edición de metadatos (lo que llevará todo lo publicado)
        self.editor = MetaEditor(settings)
        self.editor.changed.connect(self._refresh_preview)
        self._gates: list = []
        grid_v.addWidget(self._gated(self.editor, tr("Imágenes"), "red"), 0, 1)

        # abajo-izquierda: contenido del NUP
        left = QVBoxLayout()
        left.setContentsMargins(12, 10, 12, 12)
        left.setSpacing(8)
        he = QLabel(tr("Estructura"))
        he.setObjectName("h2")
        left.addWidget(he)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Nombre"), tr("Tamaño"), tr("Guardado"), tr("Códec"), "SHA-256"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, 5):
            self.tree.header().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        left.addWidget(self.tree, 1)
        grid_v.addWidget(self._gated(card(left, tone="orange"), tr("Estructura"), "orange"), 1, 0)

        # abajo-derecha: salida
        right = QVBoxLayout()
        right.setSpacing(10)
        pub = QVBoxLayout()
        pub.setContentsMargins(12, 10, 12, 12)
        pub.setSpacing(8)
        hp = QLabel(tr("Salida"))
        hp.setObjectName("h2")
        pub.addWidget(hp)
        self.preview = PublishPreview()
        pub.addWidget(self.preview, 1)
        prow = QHBoxLayout()
        self.out = OutputRow()
        self.out.changed.connect(self._out_changed)
        prow.addWidget(self.out)
        prow.addStretch()
        self.b_all = QPushButton(tr("CONVERTIR"))
        self._all_tip = tr("Extrae junto al NUP (carpeta RAW) y genera lo indicado en TUNEADOS\\[TitleID]\\ "
                           "con los metadatos editados. El NUP no se toca.")
        self.b_all.setToolTip(self._all_tip)
        self._has_base = False
        self._verified: bool | None = None
        self._verified_at = ""
        self.b_all.setObjectName("primary")
        self.b_all.clicked.connect(self.extract_all)
        prow.addWidget(self.b_all)
        pub.addWidget(recommended_lines())
        pub.addLayout(prow)
        right.addWidget(card(pub, tone="gold"), 1)
        rw = QWidget()
        rw.setLayout(right)
        right.setContentsMargins(0, 0, 0, 0)
        grid_v.addWidget(self._gated(rw, tr("Salida"), "gold"), 1, 1)
        jobs.busy_changed.connect(self._busy)

    # ------------------------------------------------------------------
    def _busy(self, on: bool):
        for b in (self.b_verify, self.open_btn, self.drop):
            b.setEnabled(not on)
        self._gate_base(on)

    def _gate_base(self, busy: bool = False):
        """Nada se hace sin verificar (y que salga bien). Sin juego base no se puede extraer."""
        ver = bool(self.reader) and self._verified is True
        ok = ver and self._has_base
        self.b_all.setEnabled(ok and not busy)
        self.out.setEnabled(ok and not busy)
        if not self.out.anything():
            self.b_all.setEnabled(False)
        why = tr(VERIFY_FIRST) if not ver else ("" if self._has_base else tr(NO_BASE_MSG))
        self.b_all.setToolTip(self._all_tip if ok else why)
        self._show_verify()

    def _gated(self, real: QWidget, title: str, tone: str) -> QStackedWidget:
        """Recuadro con dos caras: un aviso (sin ningún dato) hasta que el NUP se verifica, y el real después."""
        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        h = QLabel(title)
        h.setObjectName("h2")
        lay.addWidget(h)
        lay.addStretch()
        msg = QLabel("")
        msg.setAlignment(Qt.AlignCenter)
        msg.setWordWrap(True)
        lay.addWidget(msg)
        lay.addStretch()
        st = QStackedWidget()
        st.addWidget(card(lay, tone=tone))
        st.addWidget(real)
        self._gates.append((st, msg))
        return st

    def _show_verify(self):
        st = self._verified
        for stack, msg in self._gates:
            stack.setCurrentIndex(1 if st is True else 0)
            if st is False:
                msg.setText(tr("✖ El NUP no ha pasado la verificación:\nno se muestra nada ni se puede hacer nada con él."))
                msg.setStyleSheet("color:#ff6b6b; font-weight:600;")
            else:
                msg.setText(tr("⏳ Verifica el NUP para ver esta información\n(botón «Verificar integridad» de la ficha)."))
                msg.setStyleSheet("color:#ffb020; font-weight:600;")
        st = self._verified
        if st is True:
            self.l_verify.setText(tr("✔ Verificado {fecha}", fecha=self._verified_at).strip())
            self.l_verify.setToolTip(tr("Estructura, TOC y SHA-256 de todos los archivos: correctos."))
            self.l_verify.setStyleSheet("color:#2ecc71; font-weight:600;")
            self.b_verify.setText(tr("Verificar de nuevo"))
        elif st is False:
            self.l_verify.setText(tr("✖ Dañado: bloqueado"))
            self.l_verify.setToolTip(tr("La verificación ha encontrado archivos dañados: no se puede hacer nada con este NUP."))
            self.l_verify.setStyleSheet("color:#ff6b6b; font-weight:600;")
            self.b_verify.setText(tr("Verificar integridad (SHA-256)"))
        else:
            self.l_verify.setText("")                 # sin verificar: basta con el botón
            self.l_verify.setToolTip("")
            self.l_verify.setStyleSheet("color:#ffb020; font-weight:600;")
            self.b_verify.setText(tr("Verificar integridad (SHA-256)"))

    def open(self, path: str) -> None:
        if self.jobs.busy:
            QMessageBox.information(self, tr("Ocupado"), tr("Espera a que termine la operación en curso."))
            return
        try:
            r = NupReader(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, tr("No se pudo abrir"), f"{os.path.basename(path)}\n\n{e}")
            return
        if self.reader:
            self.reader.close()
        self.reader = r
        self.drop.hide()
        self.open_btn.show()
        self.scroll.show()
        self._fill()

    def _fill(self) -> None:
        r = self.reader
        self._has_base = has_base(p.rec.kind for p in r.packages)
        self._verified, self._verified_at = None, ""     # verificación obligatoria cada vez que se abre
        self._gate_base(self.jobs.busy)
        pkg, m = r.app_meta()
        lang = self.settings.value("title_lang", "es")
        self.title.setText(best_title(m, lang) or os.path.basename(r.path))
        kinds = ", ".join(tr(p.kind_label) + (f" {F.version_text(p.rec.version)}" if p.rec.kind == 1 else "")
                          for p in r.packages)
        self.subtitle.setText(f"{m.publisher or tr('Editor desconocido')}  ·  {kinds}")
        self.icon.set_bytes(m.icon)
        self.f_tid.set(pkg.title_id_hex)
        last_upd = max((p for p in r.packages if p.rec.kind == 1), key=lambda p: p.rec.version, default=None)
        ver = m.display_version or (F.version_text(last_upd.rec.version) if last_upd else "base")
        self.f_ver.set(ver)
        self.f_bid.set(build_id_text(m.build_id) or None)
        parts = " " + tr("en {n} partes", n=len(r.parts)) if len(r.parts) > 1 else ""
        st = r.stats()
        self.f_size.set(f"{fmt_size(r.f.size)}{parts} (" + tr("descomprimido {size}", size=fmt_size(st['unpacked'])) + ")")
        while self.codecs.count():
            w = self.codecs.takeAt(0).widget()
            if w:
                w.deleteLater()
        for c, (n, unp, sto) in st["by_codec"].items():
            if n:
                lb = QLabel(f"  {CODEC_NAME[c]}: " + tr("{n} archivos", n=n) + f" · {fmt_size(sto)}  ")
                bg, fg = CODEC_CHIP[c]
                if self.settings.value("theme", "dark") == "light":
                    fg = CODEC_CHIP_LIGHT_FG[c]
                lb.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 8px; padding: 3px; font-weight: 600;")
                self.codecs.addWidget(lb)
        self.codecs.addStretch()
        self._fill_tree()
        # metadatos: editor «LSM NUP Studio» y versión automática, como en Empaquetar
        self.editor.set_values(best_title(m, lang) or m.title or "", default_publisher(),
                               auto_version([p.rec for p in r.packages]), m.icon, pkg.title_id_hex,
                               build_id=m.build_id)
        self._orig_title = best_title(m, lang) or m.title or ""
        self.out.reset()                       # NUP RAW + carpeta NX2-Flow + exFAT por defecto, cada vez
        self._refresh_preview()

    def _fill_tree(self) -> None:
        r = self.reader
        self.tree.clear()
        for pkg in r.packages:
            label = f"{tr(pkg.kind_label)}  ·  {pkg.title_id_hex}"
            if pkg.rec.kind == 1:
                label += f"  ·  {F.version_text(pkg.rec.version)}"
            if pkg.standalone:
                label += "  ·  " + tr("independiente")
            top = QTreeWidgetItem([label])
            top.setData(0, ROLE_PKG, pkg.index)
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            total = self._add_dir(top, pkg.rec.root_dir, pkg.index)
            top.setText(1, fmt_size(total[0]))
            top.setText(2, fmt_size(total[1]))
            self._set_summary(top, total[2])
            top.setExpanded(True)

    @staticmethod
    def _set_summary(it: QTreeWidgetItem, counts: dict) -> None:
        """Carpetas y paquetes: códec(s) de lo que contienen y nº de archivos (el SHA-256 es por archivo)."""
        used = [(c, n) for c, n in sorted(counts.items()) if n]
        if len(used) == 1:
            it.setText(3, CODEC_NAME.get(used[0][0], "?"))
        elif used:
            it.setText(3, " · ".join(f"{CODEC_NAME.get(c, '?')} {n}" for c, n in used))
        n = sum(counts.values())
        it.setText(4, tr("{n} archivos", n=n) if n != 1 else tr("1 archivo"))
        it.setForeground(4, QColor("#8a8f98"))

    def _add_dir(self, parent: QTreeWidgetItem, di: int, pkg_index: int) -> tuple[int, int, dict]:
        r = self.reader
        tot_u = tot_s = 0
        counts: dict[int, int] = {}
        for is_dir, idx in r.node_children(di):
            if is_dir:
                it = QTreeWidgetItem([r.dirs[idx].name.decode("utf-8", "replace") + "/"])
                it.setData(0, ROLE_PKG, pkg_index)
                parent.addChild(it)
                u, s, c = self._add_dir(it, idx, pkg_index)
                it.setText(1, fmt_size(u))
                it.setText(2, fmt_size(s))
                self._set_summary(it, c)
                tot_u += u
                tot_s += s
                for k, v in c.items():
                    counts[k] = counts.get(k, 0) + v
            else:
                fr = r.files[idx]
                it = QTreeWidgetItem([fr.name.decode("utf-8", "replace"), fmt_size(fr.size),
                                      fmt_size(fr.extent_size), CODEC_NAME.get(fr.codec, "?"),
                                      fr.sha256.hex()[:16] + "…"])
                it.setToolTip(4, fr.sha256.hex())
                it.setData(0, ROLE_FILE, idx)
                it.setData(0, ROLE_PKG, pkg_index)
                parent.addChild(it)
                tot_u += fr.size
                tot_s += fr.extent_size
                counts[fr.codec] = counts.get(fr.codec, 0) + 1
        return tot_u, tot_s, counts

    # ------------------------------------------------------------------
    def _dest(self, name: str) -> str:
        """La carpeta extraída va junto al NUP, con el nombre del NUP (sin .nup)."""
        return os.path.join(os.path.dirname(os.path.abspath(self.reader.parts[0])), name)

    def extract_all(self):
        if not self.reader:
            return
        if self._verified is not True:
            QMessageBox.information(self, tr("Verificación obligatoria"), tr(VERIFY_FIRST))
            return
        if not self._has_base:
            QMessageBox.information(self, tr("Sin juego base"), tr(NO_BASE_MSG))
            return
        missing = self.editor.missing_images()            # el icono y el banner tienen que estar
        if missing:
            QMessageBox.warning(self, tr("Faltan imágenes"),
                                tr("Antes de convertir falta {what}.", what=tr(" y ").join(missing)) + "\n\n" +
                                tr("Ponlo en «Imágenes» con «Archivo…» o «Enlace…»."))
            return
        stem = os.path.basename(self.reader.parts[0]).split(".nup")[0]
        tid = self.reader.app_meta()[0].title_id_hex
        dest = self._dest(stem)
        site = app_dir()                     # TUNEADOS va en la carpeta del programa
        try:   # lo que hubiera de este Title ID en TUNEADOS y SALIDA se borra al empezar: siempre limpio
            self._app_meta()                 # valida el Build ID antes de empezar
            bundle_name(tid)                 # y el Title ID
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, tr("No se puede extraer"), str(e))
            return
        plan = plan_extract(self.reader)
        reader = self.reader

        app = self._app_meta()
        ch = self.out.choice()

        def job(progress=None, cancelled=None):
            # Siempre limpio: fuera lo de antes (carpeta RAW junto al NUP, TUNEADOS y SALIDA de este Title ID),
            # aunque lo nuevo sea igual. Si algo falla o se cancela, no queda nada de nada.
            try:
                wipe_previous(site, tid, [dest], progress)       # «Preparando carpeta» si hay algo que borrar
                # 1) NUP -> carpeta RAW (junto al NUP) con los metadatos editados (icon.jpg)
                n = extract(reader, dest, plan, progress=phased(progress, N_("Extrayendo carpeta")),
                            cancelled=cancelled, app_meta=app)
                # 2) carpeta RAW -> NUP con la compresión elegida -> TUNEADOS y SALIDA (común con Crear NUP)
                pr = publish_from_raw_folder(dest, app, tid, site, progress=progress, clean=True,
                                             cancelled=cancelled, cache_dir=None, **ch)
            except BaseException:
                shutil.rmtree(dest, ignore_errors=True)
                clear_title(site, tid)
                raise
            return n, pr

        def done(res):
            n, pr = res
            msg = "\n".join([tr("Carpeta RAW: {n} archivos verificados (SHA-256) en:", n=n), dest, ""]
                            + publish_summary(pr, tid) + ["  " + tr("(el NUP original no se ha tocado)")])
            self._refresh_preview()
            QMessageBox.information(self, tr("Extraído"), msg)
        self.jobs.run(N_("Extrayendo carpeta"), job, label=tr("Extraer"), on_done=done,
                      on_error=lambda m: QMessageBox.critical(self, tr("Error al extraer"), m))

    def _out_changed(self):
        self._refresh_preview()
        self._gate_base(self.jobs.busy)

    def _refresh_preview(self, *_):
        if not self.reader or not hasattr(self, "preview"):
            return
        if not self._has_base:
            self.preview.show_message(tr("No se prepara: falta el juego base (no se puede extraer)"))
            return
        a = self.editor
        self.preview.refresh(app_dir(), self.reader.app_meta()[0].title_id_hex, a.e_title.text().strip(),
                             a.e_ver.text().strip(), self.reader.stats()["unpacked"], self.out.choice())

    def _app_meta(self):
        """Lo editado + lo que no se edita (control.nacp; títulos por idioma si el título no cambió)."""
        app = self.editor.app_meta()
        orig = app_meta_from_nup(self.reader)
        app.nacp = orig.nacp
        if app.title == self._orig_title:
            app.title = orig.title if orig.title else app.title
            app.titles = orig.titles
        return app

    def do_verify(self):
        if not self.reader:
            return

        path = self.reader.path

        def done(problems):
            if self.reader is None or self.reader.path != path:
                return
            if problems:
                self._verified, self._verified_at = False, ""
                self._gate_base(self.jobs.busy)
                QMessageBox.warning(self, tr("Verificación: NUP dañado"),
                                    tr("No se puede extraer ni preparar nada con este NUP.") + "\n\n"
                                    + "\n".join(problems[:30]) + ("\n…" if len(problems) > 30 else ""))
            else:
                import datetime
                self._verified, self._verified_at = True, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                self._gate_base(self.jobs.busy)
        self.jobs.run(N_("Verificando NUP"), verify, self.reader, True, label=tr("Verificar"), on_done=done,
                      on_error=lambda m: QMessageBox.critical(self, tr("Error"), m))

