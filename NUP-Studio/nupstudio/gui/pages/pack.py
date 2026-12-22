"""Pestaña «Crear NUP»: carpeta de dump (RAW) -> .nup. Misma estructura que «Extraer NUP»."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
                               QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ...core import format as F
from ...core.archive import NLAUNCHER_TAG, NUP_TAG, RAW_FILES_TAG, bundle_name
from ...core.checkraw import verify_folder
from ...core.metaedit import AppMeta, build_id_text
from ...core.naming import auto_version, default_publisher, nup_filename
from ...core.parts import find_parts
from ...core.pipeline import NO_BASE_MSG, clear_title, has_base, publish_from_raw_folder, wipe_previous
from ...core.sources import auto_metadata, discover
from ...i18n import N_, tr
from ... import edicion
from ..meta_editor import MetaEditor
from ..publish_preview import PublishPreview
from ..widgets import recommended_lines, CopyField, DropZone, IconView, JobBar, OutputRow, app_dir, card, fmt_size, muted

VERIFY_FIRST = N_("Primero verifica la carpeta (botón «Verificar carpeta»): hasta que la verificación salga "
                  "bien no se puede crear el NUP.")
CHIP = ("rgba(241,191,0,0.20)", "#f1bf00", "#7a5c00")      # fondo, texto (oscuro), texto (claro): gualda


def pack_job(folder: str, out: str, app: AppMeta, zstd: bool, zlevel: int | None, lz4b: bool, split_mode: str,
             title_id: str, tid_override: int | None, site: str, fat32: bool = False, nx2flow: bool = True,
             want_nup: bool = True, want_folder: bool = True, formats: list | None = None,
             folders: list | None = None, progress=None, cancelled=None, covers_dir: str | None = None):
    """Carpeta (RAW) -> NUP RAW junto a ella -> TUNEADOS y SALIDA. Siempre limpio: fuera lo de antes (el NUP
    junto a la carpeta y TUNEADOS/SALIDA de este Title ID), aunque lo nuevo sea igual. Si algo falla o se
    cancela, no queda nada de nada."""
    def drop_local():
        for p in find_parts(out) if os.path.exists(out) else []:
            os.remove(p)
    try:
        wipe_previous(site, title_id, [out], progress)   # «Preparando carpeta» si hay algo que borrar
        pr = publish_from_raw_folder(folder, app, title_id, site, zstd=zstd, zstd_level=zlevel or 3,
                                     lz4b=lz4b, local_nup=out,
                                     split_mode=split_mode, title_id_override=tid_override,
                                     progress=progress, cancelled=cancelled, cache_dir=None, fat32=fat32,
                                     clean=True, nx2flow=nx2flow, want_nup=want_nup, want_folder=want_folder,
                                     formats=formats, folders=folders)
        return pr                       # (las carátulas y el marco del icono, al pasar a la SD)
    except BaseException:
        try:
            drop_local()
        finally:
            clear_title(site, title_id)
        raise


def covers_dir(settings) -> str | None:
    """La caché, si en Ajustes están activadas las carátulas para NX2-Flow (por defecto, sí)."""
    if str(settings.value("nx2flow_covers", "true")).lower() in ("false", "0"):
        return None
    from ..meta_dialog import cache_dir
    return cache_dir()


def forced_editor() -> str:
    """El editor que llevan el NUP y las carátulas, siempre el mismo."""
    return edicion.FIXED_EDITOR or default_publisher()


def add_covers(pr, tid: str, app, cache: str | None, progress=None, site: str | None = None) -> None:
    """Portada y caja compuestas (icono en grande, nombre y editor) en las carpetas de la consola de SALIDA."""
    pr.cover_src = ""
    if not cache:
        return
    from ... import log
    from ...core.covers import add_to_salida
    try:
        if add_to_salida(pr, tid, getattr(pr, "icon", None) or app.icon, app.title or "", forced_editor()):
            pr.cover_src = "compuesta"
            log.info("carátulas %s «%s»: compuestas", tid, app.title)
    except Exception as e:  # noqa: BLE001
        log.warn("carátulas %s: %s", tid, e)


def publish_summary(pr, tid: str) -> list[str]:
    """Líneas de resumen comunes a Crear NUP y Extraer NUP."""
    raw = pr.variants[0]
    by_tag = {v.tag: v for v in pr.variants}
    lines = [tr("Guardado en: {path}", path=pr.root),
             f"  {bundle_name(tid, raw.tag)}: «{raw.names[0]}» · {fmt_size(sum(r.size for r in raw.nups))}",
             "", tr("Para subir: {path}", path=pr.final_root),
             "  " + tr("Lo de la consola ya va en nx2-flow\\games: copia el contenido de su carpeta a la raíz de la SD.")]
    sd = "nx2-flow\\games\\"
    for tag, paths in pr.final_nups:
        v = by_tag.get(tag)
        size = f" · {fmt_size(sum(r.size for r in v.nups))}" if v else ""
        lines.append(f"  {bundle_name(tid, tag)}: «{sd}{os.path.basename(paths[0])}»{size} (N Launcher · NX2-Flow)")
    for tag, paths in pr.final_folders:
        if tag == NLAUNCHER_TAG:
            lines.append(f"  {bundle_name(tid, tag)}: «switch\\n-launcher\\{os.path.basename(paths[0])}\\game» (N Launcher)")
            continue
        kind = "RAW" if tag == RAW_FILES_TAG else "NX2-Flow"
        lines.append(f"  {bundle_name(tid, tag)}: «{'' if tag == RAW_FILES_TAG else sd}{os.path.basename(paths[0])}» ({kind})")
    if getattr(pr, "cover_src", ""):
        lines.append("  " + tr("Carátula para NX2-Flow: en nx2-flow\\covers"))
    return lines


class PackPage(QWidget):
    """Misma estructura que «Extraer NUP»:
         arriba:  [ información de la carpeta + Verificar ]   [ metadatos ]
         abajo:   [ estructura (paquetes y archivos)       ]   [ salida + Crear NUP ]
    Imágenes, Estructura y Salida no se muestran hasta que la carpeta se ha verificado."""

    def __init__(self, jobs: JobBar, settings):
        super().__init__()
        self.jobs, self.settings = jobs, settings
        self.src: str | None = None
        self.pkgs = []
        self.nacp: bytes | None = None
        self.loc_titles: dict[str, str] = {}
        self._auto_title = ""       # título leído del dump: si lo cambias, fuera los títulos por idioma
        self._verified: bool | None = None
        self._verified_at = ""
        self._raw_errors: list[str] = []
        self._gates: list = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # ── Cabecera ────────────────────────────────────────────────────────────
        head = QHBoxLayout()
        t = QLabel(tr("Crear NUP"))
        t.setObjectName("h1")
        head.addWidget(t)
        head.addStretch(1)
        self.open_btn = QPushButton(tr("Abrir otra…"))
        self.open_btn.clicked.connect(lambda: self.drop.mousePressEvent(None))
        self.open_btn.hide()
        head.addWidget(self.open_btn)
        root.addLayout(head)

        self.drop = DropZone(tr("Suelta aquí la carpeta del dump"), tr("o haz clic para elegirla"), mode="dir")
        self.drop.picked.connect(lambda ps: self.load(ps[0]))
        root.addWidget(self.drop, 1)

        # ── Vista de la carpeta ────────────────────────────────────────────────
        self.view = QWidget()
        self.view.hide()
        grid_v = QGridLayout(self.view)
        grid_v.setContentsMargins(0, 0, 0, 0)
        grid_v.setHorizontalSpacing(12)
        grid_v.setVerticalSpacing(10)
        grid_v.setColumnStretch(0, 11)
        grid_v.setColumnStretch(1, 10)
        grid_v.setRowStretch(1, 1)
        root.addWidget(self.view, 1)

        # arriba-izquierda: lo que se lee de la carpeta
        info = QHBoxLayout()
        info.setContentsMargins(12, 12, 12, 12)
        info.setSpacing(14)
        self.icon = IconView(112)
        info.addWidget(self.icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        h = QLabel(tr("Información de la carpeta"))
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
            grid.addWidget(f, i, 0)
        col.addLayout(grid)
        chips_w = QWidget()                           # un indicador por paquete (como los códecs en Extraer NUP)
        self.chips = QHBoxLayout(chips_w)
        self.chips.setContentsMargins(0, 0, 0, 0)
        col.addWidget(chips_w)
        self.l_wait = QLabel("")                      # sin verificar: solo esto (ningún dato de la carpeta)
        self.l_wait.setWordWrap(True)
        self.l_wait.setStyleSheet("color:#ffb020; font-weight:600;")
        col.addWidget(self.l_wait)
        self.raw_lbl = QLabel("")                     # problemas de la carpeta (estructura, NSO recortados…)
        self.raw_lbl.setWordWrap(True)
        col.addWidget(self.raw_lbl)
        col.addStretch()
        vrow = QHBoxLayout()                          # verificar va con la ficha (obligatorio)
        self.l_verify = QLabel("")
        self.l_verify.setWordWrap(False)
        vrow.addWidget(self.l_verify, 1)
        self.b_verify = QPushButton(tr("Verificar carpeta"))
        self.b_verify.setObjectName("gold")
        self.b_verify.setToolTip(tr("Comprueba la estructura RAW y lee entero cada archivo de la carpeta."))
        self.b_verify.clicked.connect(self.do_verify)
        vrow.addWidget(self.b_verify)
        col.addLayout(vrow)
        info.addLayout(col, 1)
        grid_v.addWidget(card(info, tone="gold"), 0, 0)
        self._info_widgets = [self.icon, self.title, self.subtitle, self.f_tid, self.f_ver, self.f_bid,
                              self.f_size, chips_w, self.raw_lbl]

        # arriba-derecha: metadatos (los mismos campos que en Extraer NUP, más el Title ID)
        self.editor = MetaEditor(settings, with_tid=True)
        self.editor.changed.connect(self._refresh_preview)
        grid_v.addWidget(self._gated(self.editor, tr("Imágenes"), "red"), 0, 1)

        # abajo-izquierda: estructura (paquetes como en Extraer NUP; carpetas al desplegar)
        left = QVBoxLayout()
        left.setContentsMargins(12, 10, 12, 12)
        left.setSpacing(8)
        he = QLabel(tr("Estructura"))
        he.setObjectName("h2")
        left.addWidget(he)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Nombre"), tr("Tamaño"), tr("Archivos")])
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for i in (1, 2):
            self.tree.header().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.tree.itemExpanded.connect(self._expand_dir)
        left.addWidget(self.tree, 1)
        grid_v.addWidget(self._gated(card(left, tone="orange"), tr("Estructura"), "orange"), 1, 0)

        # abajo-derecha: salida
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
        self.b_go = QPushButton(tr("CONVERTIR"))
        self.b_go.setObjectName("primary")
        self.b_go.setToolTip(tr("Crea el NUP RAW junto a la carpeta del dump y genera lo indicado en TUNEADOS y "
                                "SALIDA con los metadatos editados. La carpeta no se toca."))
        self.b_go.clicked.connect(self.start)
        prow.addWidget(self.b_go)
        pub.addWidget(recommended_lines())
        pub.addLayout(prow)
        grid_v.addWidget(self._gated(card(pub, tone="gold"), tr("Salida"), "gold"), 1, 1)
        # columnas siempre al mismo ancho (11:10), se vea o no la información
        from PySide6.QtWidgets import QSizePolicy
        for r in range(2):
            for c in range(2):
                w = grid_v.itemAtPosition(r, c).widget()
                w.setSizePolicy(QSizePolicy.Ignored, w.sizePolicy().verticalPolicy())
        jobs.busy_changed.connect(self._busy)

    def _out_changed(self):
        self._refresh_preview()
        self._gate(self.jobs.busy)

    # --- verificación obligatoria (igual que en Extraer NUP) ---------------------------------
    def _gated(self, real: QWidget, title: str, tone: str) -> QStackedWidget:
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

    def _busy(self, on: bool):
        for b in (self.b_verify, self.open_btn, self.drop):
            b.setEnabled(not on)
        self._gate(on)

    def _gate(self, busy: bool = False):
        ver = bool(self.pkgs) and self._verified is True
        base = has_base(p.kind for p in self.pkgs)
        ok = ver and base
        for w in (self.b_go, self.out):
            w.setEnabled(ok and not busy)
        if not self.out.anything():
            self.b_go.setEnabled(False)
        self.b_go.setToolTip(tr(VERIFY_FIRST) if not ver else ("" if base else tr(NO_BASE_MSG)))
        st = self._verified
        shown = st is not None                        # hasta pulsar «Verificar carpeta», ningún dato
        for w in self._info_widgets:
            w.setVisible(shown and (w is not self.raw_lbl or bool(self.raw_lbl.text())))
        self.l_wait.setVisible(not shown)
        self.l_wait.setText("⏳ " + tr("Verifica la carpeta para ver esta información\n(botón «Verificar "
                                      "carpeta» de la ficha).") if not shown else "")
        for stack, msg in self._gates:
            stack.setCurrentIndex(1 if st is True else 0)
            if st is False:
                msg.setText("✖ " + tr("La carpeta no ha pasado la verificación:\nno se muestra nada ni se puede "
                                      "hacer nada con ella."))
                msg.setStyleSheet("color:#ff6b6b; font-weight:600;")
            else:
                msg.setText("⏳ " + tr("Verifica la carpeta para ver esta información\n(botón «Verificar "
                                      "carpeta» de la ficha)."))
                msg.setStyleSheet("color:#ffb020; font-weight:600;")
        if st is True:
            self.l_verify.setText(tr("✔ Verificado {fecha}", fecha=self._verified_at).strip())
            self.l_verify.setStyleSheet("color:#2ecc71; font-weight:600;")
            self.b_verify.setText(tr("Verificar de nuevo"))
        elif st is False:
            self.l_verify.setText(tr("✖ Dañado: bloqueado"))
            self.l_verify.setStyleSheet("color:#ff6b6b; font-weight:600;")
            self.b_verify.setText(tr("Verificar carpeta"))
        else:
            self.l_verify.setText("")
            self.b_verify.setText(tr("Verificar carpeta"))

    def do_verify(self):
        if not self.pkgs:
            return
        path, pkgs = self.src, list(self.pkgs)

        def done(res):
            if self.src != path:
                return
            errs, warns = res
            import datetime
            self._verified = not errs
            self._verified_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M") if not errs else ""
            self._show_raw(errs, warns)
            self._fill_chips(self._pkg_state(errs, warns))
            self._gate(self.jobs.busy)
            if errs:
                QMessageBox.warning(self, tr("Verificación: carpeta no válida"),
                                    tr("No es una carpeta RAW utilizable:") + "\n\n• " + "\n• ".join(errs[:30]))
        self.jobs.run(N_("Verificando carpeta"), verify_folder, path, pkgs, label=tr("Verificar carpeta"),
                      on_done=done, on_error=lambda m: QMessageBox.critical(self, tr("Error"), m))

    def _show_raw(self, errs: list[str], warns: list[str] | None):
        """Avisos de la carpeta bajo los datos (los errores también salen al verificar)."""
        self._raw_errors = errs
        lines = []
        if self.pkgs and not has_base(p.kind for p in self.pkgs):
            lines.append("✖ " + tr("Falta el juego base (base/): las partes sueltas no se preparan para publicar."))
        lines += ["✖ " + e for e in errs] + ["⚠ " + w for w in (warns or [])]
        for p in self.pkgs:
            if p.damaged:
                lines.append("⚠ " + f"{p.label}: " + tr("NSO recortado: {files} — ¿copiado por FTP en modo texto?",
                             files=", ".join(f"{n} (-{b} B)" for n, b in p.damaged)))
        self.raw_lbl.setText("\n".join(lines))
        self.raw_lbl.setStyleSheet("color:#ff6b6b;" if any(x.startswith("✖") for x in lines) else "color:#ffb020;")
        self.raw_lbl.setVisible(bool(lines))

    def _fill_chips(self, state: dict) -> None:
        """Un indicador por paquete; tras verificar, con su estado: ✔ bien, ⚠ aviso, ✖ error."""
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        light = self.settings.value("theme", "dark") == "light"
        for p in self.pkgs:
            mark = state.get(p.label, "")
            lb = QLabel(f"  {mark + ' ' if mark else ''}{p.label} · {fmt_size(p.size)}  ")
            lb.setToolTip(self._n_files(p.files))
            bg, fg = CHIP[0], (CHIP[2] if light else CHIP[1])
            if mark == "✖":
                bg, fg = "rgba(198,11,30,0.28)", ("#a00818" if light else "#ff6b70")
            lb.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 8px; padding: 3px; font-weight: 600;")
            self.chips.addWidget(lb)
        self.chips.addStretch()

    def _pkg_state(self, errs: list[str], warns: list[str]) -> dict:
        out = {}
        for p in self.pkgs:
            if p.damaged or any(e.startswith(p.label + ":") for e in errs):
                out[p.label] = "✖"
            elif any(w.startswith(p.label + ":") for w in warns):
                out[p.label] = "⚠"
            else:
                out[p.label] = "✔"
        return out

    # --- árbol --------------------------------------------------------------------------
    @staticmethod
    def _dir_stats(path: str) -> tuple[int, int]:
        n = s = 0
        for r, _d, fs in os.walk(path):
            for f in fs:
                n += 1
                s += os.path.getsize(os.path.join(r, f))
        return n, s

    def _fill_dir(self, parent, path: str):
        try:
            entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return
        for e in entries:
            if e.is_dir(follow_symlinks=False):
                n, size = self._dir_stats(e.path)
                it = QTreeWidgetItem([e.name + "/", fmt_size(size), self._n_files(n)])
                it.setData(0, Qt.UserRole, e.path)
                it.addChild(QTreeWidgetItem(["…"]))       # marcador: se carga al desplegar
            else:
                it = QTreeWidgetItem([e.name, fmt_size(e.stat().st_size), ""])
            it.setForeground(2, QColor("#8a8f98"))
            parent.addChild(it)

    @staticmethod
    def _n_files(n: int) -> str:
        return tr("{n} archivos", n=n) if n != 1 else tr("1 archivo")

    def _expand_dir(self, item):
        path = item.data(0, Qt.UserRole)
        if path and item.childCount() == 1 and item.child(0).text(0) == "…":
            item.takeChild(0)
            self._fill_dir(item, path)

    def _fill_tree(self):
        self.tree.clear()
        for p in self.pkgs:
            label = f"{p.label}  ·  {p.title_id:016X}"
            top = QTreeWidgetItem([label, fmt_size(p.size), self._n_files(p.files)])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setForeground(2, QColor("#8a8f98"))
            self.tree.addTopLevelItem(top)
            self._fill_dir(top, p.path)
            top.setExpanded(True)

    # ------------------------------------------------------------------
    def _refresh_preview(self, *_):
        if not hasattr(self, "preview") or not self.pkgs:
            return
        if not has_base(p.kind for p in self.pkgs):
            self.preview.show_message(tr("No se prepara: falta el juego base (base/)"))
            return
        e = self.editor
        self.preview.refresh(app_dir(), self._tid(), e.e_title.text().strip(), e.e_ver.text().strip(),
                             sum(p.size for p in self.pkgs) or None, self.out.choice())

    def _tid(self) -> str:
        t = self.editor.e_tid.text().strip().upper()
        return t or next((f"{p.title_id:016X}" for p in self.pkgs if p.title_id), "")

    def _out_path(self) -> str:
        """El NUP RAW va junto a la carpeta del dump: «Título [versión] [RAW].nup»."""
        e = self.editor
        return os.path.join(os.path.dirname(os.path.normpath(self.src)),
                            nup_filename(e.e_title.text(), e.e_ver.text().strip(), "raw"))

    def load(self, path: str):
        if self.jobs.busy:
            QMessageBox.information(self, tr("Ocupado"), tr("Espera a que termine la operación en curso."))
            return
        if not os.path.isdir(path):
            QMessageBox.warning(self, tr("No es una carpeta"), path)
            return
        try:
            pkgs = discover(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, tr("Error al analizar"), str(e))
            return
        if not pkgs:
            QMessageBox.warning(self, tr("Sin paquetes"), tr("No se encontró base/, updates/, dlc/ ni exefs/romfs."))
            return
        self.src, self.pkgs = path, pkgs
        self._verified, self._verified_at = None, ""      # verificación obligatoria cada vez que se elige
        am = auto_metadata(path)
        self.nacp, self.loc_titles = am.nacp, am.titles
        self._auto_title = am.title or ""
        base = next((p for p in pkgs if p.kind == F.Kind.BASE), None) or \
            next((p for p in pkgs if p.kind == F.Kind.UPDATE), None)
        tid = f"{base.title_id:016X}" if base and base.title_id else ""
        icon = None
        if am.icon_path:
            try:
                from ...core.icons import normalize_icon
                with open(am.icon_path, "rb") as fh:
                    icon = normalize_icon(fh.read())
            except Exception:  # noqa: BLE001
                icon = None
        # ficha: lo que se lee de la carpeta
        self.title.setText(am.title or os.path.basename(os.path.normpath(path)))
        self.subtitle.setText(", ".join(p.label for p in pkgs))
        self.icon.set_bytes(icon)
        self.f_tid.set(tid or None)
        self.f_ver.set(auto_version(pkgs))
        self.f_bid.set((build_id_text(base.build_id) if base else "") or None)
        self.f_size.set(f"{fmt_size(sum(p.size for p in pkgs))} · " + self._n_files(sum(p.files for p in pkgs)))
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._fill_chips({})
        self._show_raw([], [])
        self._fill_tree()
        # metadatos: editor «LSM NUP Studio» y versión automática, como en Extraer NUP
        self.editor.set_values(am.title or "", default_publisher(), auto_version(pkgs), icon, tid,
                               build_id=base.build_id if base else None)
        self.editor.l_note.setText(tr("control.nacp: {n} títulos por idioma", n=len(am.titles)) if am.nacp else
                                   tr("Sin control.nacp"))
        self.editor.l_note.setToolTip("" if am.nacp else tr("Solo se guardará el título por defecto."))
        self.out.reset()                       # NUP RAW + carpeta NX2-Flow + exFAT por defecto, cada vez
        self.drop.hide()
        self.open_btn.show()
        self.view.show()
        self._gate(self.jobs.busy)
        self._refresh_preview()

    def start(self):
        if not self.pkgs:
            return
        if self._verified is not True:
            QMessageBox.information(self, tr("Verificación obligatoria"), tr(VERIFY_FIRST))
            return
        if not has_base(p.kind for p in self.pkgs):
            QMessageBox.information(self, tr("Sin juego base"), tr(NO_BASE_MSG))
            return
        missing = self.editor.missing_images()            # el icono y el banner tienen que estar
        if missing:
            QMessageBox.warning(self, tr("Faltan imágenes"),
                                tr("Antes de convertir falta {what}.", what=tr(" y ").join(missing)) + "\n\n" +
                                tr("Ponlo en «Imágenes» con «Archivo…» o «Enlace…»."))
            return
        out = self._out_path()
        if any(p.damaged for p in self.pkgs):
            if QMessageBox.question(self, tr("Dump posiblemente dañado"),
                                    tr("Algún ejecutable de exefs es más corto de lo que dice su cabecera. "
                                       "El juego probablemente no arrancará. ¿Empaquetar igualmente?")) != QMessageBox.Yes:
                return
        tid = self.editor.e_tid.text().strip()
        tid_override = None
        if tid:
            try:
                tid_override = int(tid, 16)
            except ValueError:
                QMessageBox.warning(self, tr("Title ID"), tr("Debe ser hexadecimal de 16 dígitos."))
                return
        try:
            app = self.editor.app_meta()       # Build ID: sin cambios -> el del dump
        except ValueError as e:
            QMessageBox.warning(self, tr("Build ID"), str(e))
            return
        # si cambias el título, fuera los títulos por idioma del NACP: si no, el loader mostraría esos
        app.nacp = self.nacp
        app.titles = dict(self.loc_titles) if app.title == self._auto_title else {}
        ch = self.out.choice()
        mode = "single"                        # siempre un único NUP con todo (base + updates + DLC)
        tid_str = self._tid()
        try:
            bundle_name(tid_str, NUP_TAG)        # (lo que hubiera de este Title ID se borra al empezar)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, tr("No se puede empaquetar"), str(e))
            return

        def done(pr):
            lines = [tr("NUP junto al dump: {name}", name=os.path.basename(r.path)) + f" · {fmt_size(r.size)}"
                     for r in pr.local_nups]
            lines += [""] + publish_summary(pr, tid_str) + ["  " + tr("(el dump original no se ha tocado)")]
            self._refresh_preview()
            QMessageBox.information(self, tr("NUP creado"), "\n".join(lines))
        self.jobs.run(N_("Creando NUP"), pack_job, self.src, out, app, False, None, False, mode,
                      tid_str, tid_override, app_dir(), ch["fat32"], True, ch["want_nup"],
                      ch["want_folder"], ch["formats"], ch["folders"], covers_dir=covers_dir(self.settings),
                      label=tr("Crear NUP"),
                      on_done=done, on_error=lambda m: QMessageBox.critical(self, tr("Error al crear el NUP"), m))
