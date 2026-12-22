"""Pestaña «Pasar a la SD»: busca la tarjeta SD (en un lector del PC o la consola por MTP), lista los juegos de
SALIDA («Juegos Preparados») con sus formatos, cada uno con su casilla (por defecto, la carpeta de N Launcher; los
demás solo se pueden marcar si su estructura existe en SALIDA) y, en «Lanzadores», qué versión de N Launcher y de
NX2-Flow hay en la SD y si hay una más nueva, para ponerla."""
from __future__ import annotations

import html
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QSizePolicy, QTableWidget, QVBoxLayout, QWidget)

from ...core import sdcopy, tosd
from ...core.archive import FINAL_DIR
from ...i18n import tr
from ..widgets import ALL_COLOR, JobBar, app_dir, card, fmt_size, muted, run_async

CARD_EVERY_MS = 3000          # los lectores se miran a menudo (es rápido)
MTP_EVERY = 3                 # y la consola por MTP, una de cada tres veces (va por PowerShell)


class _Header(QHeaderView):
    """Cabecera en dos niveles: arriba el grupo («NUP», «CARPETA») a lo ancho de sus columnas, y debajo cada
    columna (la conversión o el tipo de carpeta) en su color. La hoja de estilo pintaría todas igual."""

    def __init__(self, cols: dict[int, tuple[str, str, str]]):
        super().__init__(Qt.Horizontal)
        self.cols = cols                                  # columna -> (grupo, nombre, color)

    def _font(self):
        f = self.font()
        f.setBold(True)
        return f

    def paintSection(self, painter, rect, idx):
        super().paintSection(painter, rect, idx)
        if idx in self.cols:
            _group, text, color = self.cols[idx]
            painter.save()
            painter.setFont(self._font())
            painter.setPen(QColor(color))
            half = rect.height() // 2
            painter.drawText(rect.adjusted(2, half, -2, 0), Qt.AlignCenter, text)
            painter.restore()

    def paintEvent(self, e):
        super().paintEvent(e)
        from PySide6.QtGui import QPainter
        p = QPainter(self.viewport())
        p.setFont(self._font())
        spans: list[list] = []                            # [grupo, primera columna, última]
        for idx in sorted(self.cols):
            g = self.cols[idx][0]
            if spans and spans[-1][0] == g and spans[-1][2] == idx - 1:
                spans[-1][2] = idx
            else:
                spans.append([g, idx, idx])
        h = self.height() // 2
        for g, a, b in spans:
            x0 = self.sectionViewportPosition(a)
            x1 = self.sectionViewportPosition(b) + self.sectionSize(b)
            p.fillRect(x0 + 1, 1, x1 - x0 - 2, h - 2, self.palette().window())
            p.setPen(QColor("#8a8f98"))
            p.drawLine(x0 + 6, h, x1 - 6, h)
            p.setPen(self.palette().windowText().color())
            p.drawText(x0, 0, x1 - x0, h, Qt.AlignCenter, tr(g).upper())
        p.end()

    def sectionSizeFromContents(self, idx):
        sz = super().sectionSizeFromContents(idx)
        fm = QFontMetrics(self._font())
        sz.setHeight(max(sz.height(), fm.height() * 2 + 14))           # (dos niveles)
        if idx in self.cols:
            sz.setWidth(max(sz.width(), fm.horizontalAdvance(self.cols[idx][1]) + 16))
        return sz

    def width_for(self, idx: int) -> int:
        return self.sectionSizeFromContents(idx).width()


class _NameCell(QWidget):
    """Nombre del juego (recortado con «…» si no cabe, entero en la ayuda) y su Title ID debajo."""

    def __init__(self, title: str, tid: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(0)
        self.full = title
        self.lb = QLabel(title)
        self.lb.setStyleSheet("font-weight:600;")
        self.lb.setMinimumWidth(10)
        self.lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sub = QLabel(tid)
        sub.setStyleSheet("color:#8a8f98;")
        sub.setMinimumWidth(10)
        lay.addWidget(self.lb)
        lay.addWidget(sub)
        self.setToolTip(f"{title}\n{tid}")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = max(self.width() - 14, 10)
        self.lb.setText(self.lb.fontMetrics().elidedText(self.full, Qt.ElideRight, w))


class _FormatBox(QWidget):
    """Casilla centrada con el color de su formato."""

    def __init__(self, color: str, entries: list, on_change):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setAlignment(Qt.AlignCenter)
        self.ck = QCheckBox()
        self.entries = entries
        lay.addWidget(self.ck)
        if entries:
            self.ck.setStyleSheet(
                f"QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 2px solid {color}; }}"
                f"QCheckBox::indicator:checked {{ background: {color}; border-color: {color}; }}")
            e = entries[-1]
            tip = fmt_size(e.size)
            if e.label:
                tip = f"[{e.label}] · {tip}"
            self.ck.setToolTip(tip)
            self.ck.toggled.connect(lambda _on: on_change())
        else:
            self.ck.setEnabled(False)
            self.ck.setToolTip(tr("No está en SALIDA"))



class ToSdPage(QWidget):
    def __init__(self, jobs: JobBar, settings):
        super().__init__()
        self.jobs = jobs
        self.settings = settings
        self.targets: list[tosd.Target] = []
        self.games: list[tosd.SalidaGame] = []
        self.boxes: list[dict[str, _FormatBox]] = []
        self._looking = False
        self._tick = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        t = QLabel(tr("Pasar a la SD"))
        t.setObjectName("h1")
        root.addWidget(t)

        # --- la tarjeta SD ---
        s = QVBoxLayout()
        s.setContentsMargins(12, 12, 12, 12)
        h = QLabel(tr("Tarjeta SD"))
        h.setObjectName("h2")
        s.addWidget(h)
        s.addWidget(self._uplink_hint(tr("Se busca sola, de dos formas: en los lectores de tarjetas del PC y por "
                                         "MTP (abre NUP Uplink en la consola y conecta el cable USB).")))
        row = QHBoxLayout()
        self.cb_target = QComboBox()
        self.cb_target.setMinimumWidth(220)
        self.cb_target.currentIndexChanged.connect(lambda _i: (self._update_summary(), self._target_changed()))
        row.addWidget(self.cb_target, 1)
        b = QPushButton(tr("Buscar"))
        b.clicked.connect(lambda: self.look(mtp=True))
        row.addWidget(b)
        s.addLayout(row)
        self.lb_target = muted("", wrap=True)
        s.addWidget(self.lb_target)
        top = QHBoxLayout()                                        # la SD y los lanzadores, a la misma altura
        top.setSpacing(10)
        top.addWidget(card(s, tone="red"), 1)
        top.addWidget(self._launchers_card(), 1)
        root.addLayout(top)

        # --- los juegos de SALIDA ---
        g = QVBoxLayout()
        g.setContentsMargins(12, 12, 12, 12)
        hr = QHBoxLayout()
        h2 = QLabel(tr("Juegos Preparados"))
        h2.setObjectName("h2")
        hr.addWidget(h2)
        hr.addStretch()
        br = QPushButton(tr("Actualizar lista"))
        br.clicked.connect(self.reload)
        hr.addWidget(br)
        g.addLayout(hr)
        g.addWidget(muted(tr("Los juegos de SALIDA, en los formatos que haya: uno por juego. Por defecto, el "
                             "recomendado para el lanzador elegido; los demás solo se pueden marcar si están.")))
        nr = QHBoxLayout()                                         # para qué lanzador se pasa
        lb_for = QLabel(tr("Para:"))
        lb_for.setObjectName("h2")
        nr.addWidget(lb_for)
        self.cb_for = QComboBox()
        self.cb_for.addItem("N Launcher", tosd.FOR_NL)
        self.cb_for.addItem("NX2-Flow", tosd.FOR_NX2)
        saved = settings.value("tosd_for", tosd.FOR_NL) if settings is not None else tosd.FOR_NL
        self.cb_for.setCurrentIndex(max(0, self.cb_for.findData(saved)))
        self.cb_for.currentIndexChanged.connect(self._for_changed)
        nr.addWidget(self.cb_for)
        self.lb_for = muted("", wrap=True)
        nr.addWidget(self.lb_for, 1)
        g.addLayout(nr)
        self.table = QTableWidget(0, 3 + len(tosd.FORMATS))
        from ..theme import format_colors
        recolor = format_colors() or {}
        self.colors = {k: recolor.get(k, c) for k, _g, _n, c in tosd.FORMATS}
        hh = _Header({2 + i: (grp, name, self.colors[k]) for i, (k, grp, name, _c) in enumerate(tosd.FORMATS)})
        self.table.setHorizontalHeader(hh)
        self.table.setHorizontalHeaderLabels(["", tr("Juego")] + [""] * len(tosd.FORMATS) + [""])
        hh.setMinimumSectionSize(40)
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 56)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)            # el nombre: lo que sobre
        for i in range(len(tosd.FORMATS)):                         # los formatos: estrechos y fijos
            hh.setSectionResizeMode(2 + i, QHeaderView.Fixed)
            self.table.setColumnWidth(2 + i, max(64, hh.width_for(2 + i)))
        last = 2 + len(tosd.FORMATS)                               # el botón: fijo, siempre a la vista
        hh.setSectionResizeMode(last, QHeaderView.Fixed)
        self.table.setColumnWidth(last, 150)                       # (se ajusta al botón ya con el tema: _fit)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)      # (con muchos juegos, deslizador)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        g.addWidget(self.table, 1)
        self.lb_empty = muted("", wrap=True)
        g.addWidget(self.lb_empty)
        sr = QHBoxLayout()
        self.lb_sum = QLabel("")
        self.lb_sum.setObjectName("h2")
        sr.addWidget(self.lb_sum)
        sr.addStretch()
        self.btn_all = QPushButton(tr("PASAR TODOS"))
        self.btn_all.setObjectName("gold")
        self.btn_all.clicked.connect(lambda: self.send(list(range(len(self.games)))))
        sr.addWidget(self.btn_all)
        g.addLayout(sr)
        root.addWidget(card(g, tone="gold"), 1)


        self.row_btns: list[QPushButton] = []
        if jobs is not None:
            jobs.busy_changed.connect(lambda _b: self._update_summary())
        self.timer = QTimer(self)
        self.timer.setInterval(CARD_EVERY_MS)
        self.timer.timeout.connect(self._auto)
        self._sd_key = None
        self.reload()

    # ------------------------------------------------------------------ la SD
    def _fit(self) -> None:
        """Las columnas fijas, a la medida de lo que tienen con la letra del tema (monoespaciada en Matrix)."""
        hh = self.table.horizontalHeader()
        for i in range(len(tosd.FORMATS)):
            self.table.setColumnWidth(2 + i, max(64, hh.width_for(2 + i)))
        if self.row_btns:
            b = self.row_btns[0]
            b.ensurePolished()
            self.table.setColumnWidth(2 + len(tosd.FORMATS), b.sizeHint().width() + 24)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._fit)
        self.reload()
        self.look(mtp=True)
        self.timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def _auto(self):
        self._tick += 1
        self.look(mtp=self._tick % MTP_EVERY == 0)

    def look(self, mtp: bool = True) -> None:
        if self._looking:
            return
        self._looking = True
        if not self.targets:
            self.lb_target.setText(tr("Buscando la tarjeta SD…"))
        keep_mtp = [t for t in self.targets if t.kind == "mtp"]

        def work():
            cards = tosd.find_cards()
            return cards + (tosd.find_mtp() if mtp else keep_mtp)

        def done(found):
            self._looking = False
            self._set_targets(found)

        def fail(_m):
            self._looking = False
        run_async(work, done, fail)

    def _set_targets(self, found: list) -> None:
        old = self.cb_target.currentData()
        if [t.key for t in found] == [t.key for t in self.targets] and found:
            self.targets = found                       # lo mismo: solo cambian los libres
            self._update_summary()
            return
        self.targets = found
        self.cb_target.blockSignals(True)
        self.cb_target.clear()
        for t in found:
            kind = tr("lector") if t.kind == "card" else "MTP"
            extra = f" · {t.fs}" if t.fs else ""
            self.cb_target.addItem(f"{t.name}  ({kind}{extra})", t.key)
        if not found:
            self.cb_target.addItem(tr("— ninguna —"), None)
        at = self.cb_target.findData(old) if old else -1
        self.cb_target.setCurrentIndex(max(at, 0))
        self.cb_target.blockSignals(False)
        self._update_summary()
        self._target_changed()

    def target(self) -> tosd.Target | None:
        key = self.cb_target.currentData()
        return next((t for t in self.targets if t.key == key), None)

    # ------------------------------------------------------------------ SALIDA
    def reload(self) -> None:
        site = app_dir()
        self.games = tosd.scan_salida(site)
        self.table.setRowCount(0)                       # (fuera las casillas de antes: al cambiar de lanzador)
        self.table.setRowCount(len(self.games))
        self.boxes = []
        self.row_btns = []
        for r, gm in enumerate(self.games):
            ic = QLabel()
            ic.setAlignment(Qt.AlignCenter)
            if gm.icon:
                pm = QPixmap(gm.icon)
                if not pm.isNull():
                    ic.setPixmap(pm.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.table.setCellWidget(r, 0, ic)
            self.table.setCellWidget(r, 1, _NameCell(gm.title, gm.tid))
            row = {}
            marks = tosd.default_marks(gm, self.launcher())
            for i, (k, _g, _n, _color) in enumerate(tosd.FORMATS):
                box = _FormatBox(self.colors[k], gm.formats.get(k, []), self._update_summary)
                box.ck.blockSignals(True)
                box.ck.setChecked(k in marks)
                box.ck.blockSignals(False)
                self.table.setCellWidget(r, 2 + i, box)
                row[k] = box
            for group in tosd.EXCLUSIVE:                 # (van al mismo sitio de la SD: una sola)
                for k in group:
                    if k in row:
                        row[k].ck.toggled.connect(
                            lambda on, k=k, row=row, group=group: on and [row[o].ck.setChecked(False)
                                                                         for o in group if o != k and o in row])
            self.boxes.append(row)
            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(8, 0, 8, 0)
            b = QPushButton(tr("PASAR A SD"))
            b.setObjectName("primary")
            b.clicked.connect(lambda _c=False, r=r: self.send([r]))
            cl.addWidget(b)
            self.table.setCellWidget(r, 2 + len(tosd.FORMATS), cell)
            self.row_btns.append(b)
        self._apply_for()
        self.lb_empty.setVisible(not self.games)
        self.lb_empty.setText(tr("No hay juegos en {folder}.", folder=os.path.join(site, FINAL_DIR)))
        self._update_summary()

    def marked(self, rows=None) -> list[tuple[tosd.SalidaGame, list[tosd.Entry]]]:
        """[(juego, [formatos marcados])] (de las filas dadas; si no, de todas)"""
        out = []
        for i, (gm, row) in enumerate(zip(self.games, self.boxes)):
            if rows is not None and i not in rows:
                continue
            to = tosd.NUP_TO_NL if self.launcher() == tosd.FOR_NL else tosd.NUP_TO_NX2
            sel = [e for e in (gm.entry(k, to) for k, b in row.items() if b.entries and b.ck.isChecked()) if e]
            if sel:
                out.append((gm, sel))
        return out

    def launcher(self) -> str:
        return self.cb_for.currentData()

    @staticmethod
    def _uplink_hint(text):
        """El texto, con lo de entre paréntesis (abre NUP Uplink…) en naranja."""
        lb = muted("")
        a, b = text.find("("), text.rfind(")")
        if 0 <= a < b:
            lb.setTextFormat(Qt.RichText)
            lb.setText(html.escape(text[:a + 1]) + f'<span style="color:{ALL_COLOR}">'
                       + html.escape(text[a + 1:b]) + "</span>" + html.escape(text[b:]))
        else:
            lb.setText(text)
        return lb

    def _apply_for(self) -> None:
        """Qué se hace al pasar, según el lanzador elegido."""
        nl = self.launcher() == tosd.FOR_NL
        self.lb_for.setText(tr("Los NUP y la carpeta RAW, a su carpeta de juegos.") if nl else
                            tr("Los NUP RAW y LZ4B, preparados para LayeredFS; la carpeta RAW, a su carpeta de "
                               "juegos; y con sus carátulas."))

    def _for_changed(self, _i) -> None:
        if self.settings is not None:
            self.settings.setValue("tosd_for", self.launcher())
        self.reload()                                   # (lo marcado por defecto cambia con el lanzador)

    def _update_summary(self) -> None:
        sel = self.marked()
        n = sum(len(e) for _g, e in sel)
        total = sum(x.size for _g, es in sel for x in es)
        self.lb_sum.setText(tr("Marcados: {n} formatos de {g} juegos · {size}", n=n, g=len(sel),
                               size=fmt_size(total)))
        t = self.target()
        busy = bool(self.jobs and self.jobs.busy) or getattr(self, "_preparing", False)
        self.btn_all.setEnabled(bool(t) and bool(sel) and not busy)
        for r, b in enumerate(self.row_btns):
            b.setEnabled(bool(t) and bool(self.marked([r])) and not busy)
        if not t:
            self.lb_target.setText(tr("No se encuentra ninguna tarjeta SD. Métela en el lector del PC, o abre "
                                      "NUP Uplink en la consola y conecta el cable USB."))
            return
        bits = [tr("Tarjeta en un lector del PC") if t.kind == "card" else
                (tr("La consola por MTP (NUP Uplink)") if t.ours else tr("La consola por MTP"))]
        if t.free is not None:
            bits.append(tr("{free} libres de {total}", free=fmt_size(t.free), total=fmt_size(t.total or 0)))
        text = " · ".join(bits)
        if t.free is not None and total > t.free:
            text += "  ·  " + tr("Lo marcado no cabe")
        if t.kind == "card" and t.fs == "FAT32":
            text += "  ·  " + tr("FAT32: ningún archivo puede pasar de 4 GiB")
        self.lb_target.setText(text)


    # ------------------------------------------------------------------ lanzadores
    def _launchers_card(self) -> QWidget:
        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        hr = QHBoxLayout()
        h = QLabel(tr("Lanzadores"))
        h.setObjectName("h2")
        hr.addWidget(h)
        self.lb_launch = muted("", wrap=True)
        self.lb_launch.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hr.addWidget(self.lb_launch, 1)
        self.btn_check = QPushButton(tr("Comprobar"))
        self.btn_check.setToolTip(tr("Vuelve a mirar las versiones en la SD y en GitHub."))
        self.btn_check.clicked.connect(lambda: self._check_launchers(online=True))
        hr.addWidget(self.btn_check)
        lay.addLayout(hr)
        self.launch_rows: dict[str, dict] = {}
        from ...core import launchers as L
        grid = QVBoxLayout()
        grid.setSpacing(4)
        for la in L.LAUNCHERS:
            row = QHBoxLayout()
            name = QLabel(la.name)
            name.setStyleSheet("font-weight:700;")
            name.setFixedWidth(100)
            here = QLabel("—")
            here.setFixedWidth(140)
            latest = QLabel("—")
            latest.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            latest.setWordWrap(True)
            row.addWidget(name)
            row.addWidget(here)
            row.addWidget(latest, 1)
            btns = QHBoxLayout()
            btns.setSpacing(6)
            row.addLayout(btns)
            grid.addLayout(row)
            rec = QLabel(L.recommended_line(la.key))                # (recordatorio, en naranja)
            rec.setStyleSheet(f"color: {ALL_COLOR}; font-weight: 700; padding-left: 100px;")
            grid.addWidget(rec)
            self.launch_rows[la.key] = {"here": here, "latest": latest, "btns": btns, "data": None}
        lay.addLayout(grid)
        self._online: dict | None = None             # (lo de GitHub se mira una vez; «Comprobar», otra)
        self._launch_busy = False
        return card(lay)

    def _target_changed(self) -> None:
        t = self.target()
        key = t.key if t else None
        if key != self._sd_key:
            self._sd_key = key
            self._check_launchers(online=self._online is None)

    def _check_launchers(self, online: bool = False) -> None:
        if self._launch_busy:
            return
        from ...core import launchers as L
        from ...core.metasearch import http_get
        t = self.target()
        self._launch_busy = True
        self.btn_check.setEnabled(False)
        self.lb_launch.setText(tr("Mirando las versiones…"))
        cached = self._online

        def work():
            if t:
                sd = sdcopy.open_sd(t, self._staging())
                try:
                    found = L.installed_versions(sd)
                finally:
                    if hasattr(sd, "close"):
                        sd.close()
            else:
                found = [L.Launcher(la.key, la.name, la.nro) for la in L.LAUNCHERS]
            if online or cached is None:
                L.check_online(found, lambda url, headers=None: http_get(url, headers, timeout=60))
                web = {la.key: (la.stable, la.base, la.error) for la in found}
            else:
                web = cached
                for la in found:
                    la.stable, la.base, la.error = web.get(la.key, (None, None, ""))
            return found, web, bool(t)

        def done(res):
            found, web, has_sd = res
            self._online = web
            self._launch_busy = False
            self.btn_check.setEnabled(True)
            self._show_launchers(found, has_sd)

        def fail(msg):
            self._launch_busy = False
            self.btn_check.setEnabled(True)
            self.lb_launch.setText(tr("No se han podido mirar las versiones: {error}", error=msg))
        run_async(work, done, fail)

    def _show_launchers(self, found, has_sd: bool) -> None:
        busy = bool(self.jobs and self.jobs.busy)
        news = 0
        for la in found:
            row = self.launch_rows[la.key]
            row["data"] = la
            if not has_sd:
                row["here"].setText(tr("En la SD: —"))
            elif la.installed:
                row["here"].setText(tr("En la SD: {v}", v=la.installed))
            else:
                row["here"].setText(tr("En la SD: no está"))
            bits = []
            if la.stable:
                bits.append(tr("Última: {v}", v=la.stable.version))
            if la.base and la.base in la.newer():
                bits.append(tr("Mínima para el NUP LZ4B preparado: {v}", v=la.base.version))
            if la.error:
                bits.append(tr("GitHub no responde"))
                row["latest"].setToolTip(la.error)
            row["latest"].setText("  ·  ".join(bits) or "—")
            lay = row["btns"]
            while lay.count():
                w = lay.takeAt(0).widget()
                if w:
                    w.deleteLater()
            newer = la.newer() if has_sd else []
            for rel in newer:
                text = (tr("Poner {v}", v=rel.version) if not la.installed else tr("Actualizar a {v}", v=rel.version))
                b = QPushButton(text)
                b.setObjectName("primary")
                b.setEnabled(not busy)
                b.setToolTip(rel.page)
                b.clicked.connect(lambda _c=False, la=la, rel=rel: self._install(la, rel))
                lay.addWidget(b)
            if has_sd and la.installed and la.installed != "?" and not newer and la.stable:
                ok = QLabel("✔ " + tr("Al día"))
                ok.setStyleSheet("font-weight:700;")
                lay.addWidget(ok)
            news += len(newer)
        if not has_sd:
            self.lb_launch.setText(tr("Sin tarjeta SD: solo se ve lo último publicado."))
        elif news:
            self.lb_launch.setText(tr("Hay versiones más nuevas que las de la SD."))
        else:
            self.lb_launch.setText("")

    def _install(self, la, rel) -> None:
        t = self.target()
        if not t or (self.jobs and self.jobs.busy):
            return
        what = f"{la.name} {rel.version}"
        text = tr("Se descarga {what} de GitHub y se copia a la SD ({sd}), sustituyendo los archivos que ya "
                  "estén. Los juegos, las partidas y los ajustes no se tocan.", what=what, sd=t.name)
        if la.key == "nx2flow":
            text += "\n\n" + tr("Se copia todo su zip a la raíz de la SD, como pide NX2-Flow al actualizar "
                                  "(también standin.nso).")
        if rel is la.base:
            text += "\n\n" + tr("Es la {v} (pre-release): la mínima para el NUP LZ4B preparado (LayeredFS sin "
                                  "desempaquetar). Después solo se avisará de versiones oficiales nuevas.",
                                  v=rel.version)
        if QMessageBox.question(self, tr("Lanzadores"), text + "\n\n" + tr("¿Seguir?")) != QMessageBox.Yes:
            return
        from ...core import launchers as L
        from ...core.metasearch import http_get
        staging = os.path.join(self._staging(), "launchers", la.key)

        def work(progress=None, cancelled=None):
            import shutil
            shutil.rmtree(staging, ignore_errors=True)
            if progress:
                progress((0, 1, tr("Descargando {what}", what=what)))
            path = L.download(rel, lambda url, headers=None: http_get(url, headers, timeout=120), staging)
            files = L.files_to_install(la, path, staging)
            copies = [sdcopy.Copy(src, sdcopy.sd_rel(dst), os.path.getsize(src)) for src, dst in files]
            sd = sdcopy.open_sd(t, self._staging())
            try:
                sd.copy(copies, progress or (lambda p: None), cancelled or (lambda: False))
            finally:
                if hasattr(sd, "close"):
                    sd.close()
            shutil.rmtree(staging, ignore_errors=True)
            return len(copies)

        def done(n):
            self.jobs.detail.setText(tr("{what} puesto en la SD ({n} archivos)", what=what, n=n))
            self._check_launchers()

        self.timer.stop()
        self.jobs.run(tr("Actualizando {name}", name=la.name), work, label=tr("Lanzadores"),
                      on_done=lambda n: (self.timer.start(), done(n)),
                      on_error=lambda m: (self.timer.start(),
                                          QMessageBox.critical(self, tr("Lanzadores"), m)))

    # ------------------------------------------------------------------ pasar
    def _staging(self) -> str:
        return os.path.join(app_dir(), "cache", "tosd")

    def send(self, rows: list[int]) -> None:
        t = self.target()
        sel = self.marked(set(rows))
        if not t or not sel or (self.jobs and self.jobs.busy) or getattr(self, "_preparing", False):
            return
        self._preparing = True
        self._update_summary()
        self.timer.stop()
        self.lb_target.setText(tr("Preparando y mirando qué hay ya en la SD…"))
        launcher = self.launcher()
        covers = self.settings is None or str(self.settings.value("nx2flow_covers", "true")).lower() not in ("false", "0")
        run_async(lambda: sdcopy.prepare(t, sel, self._staging(), launcher=launcher, covers=covers),
                  self._prepared, self._prepare_failed)

    def _prepare_failed(self, msg: str) -> None:
        self._preparing = False
        self.timer.start()
        self._update_summary()
        QMessageBox.critical(self, tr("Pasar a la SD"), msg)

    def _prepared(self, plan) -> None:
        self._preparing = False
        self.timer.start()
        self._update_summary()
        title = tr("Pasar a la SD")
        if plan.too_big:
            QMessageBox.warning(self, title, tr("La tarjeta es FAT32 y estos archivos pasan de 4 GiB:\n\n{files}\n\n"
                                                "Crea ese formato para FAT32 (en partes) o usa una tarjeta exFAT.",
                                                files="\n".join(plan.too_big[:8])))
            return
        if not plan.fits:
            QMessageBox.warning(self, title, tr("No cabe: hacen falta {need} y en la SD quedan {free}.",
                                                need=fmt_size(plan.need), free=fmt_size(plan.target.free or 0)))
            return
        notes = list(plan.notes)
        if plan.in_donor:
            notes.append(tr("Estos juegos están puestos en un donante y no se tocan (libéralos desde NUP Uplink "
                            "o abre N Launcher):\n{games}", games="\n".join("· " + x for x in plan.in_donor)))
        if not plan.copies:
            notes.append(tr("Todo lo marcado ya está en la SD."))
            QMessageBox.information(self, title, "\n\n".join(notes))
            return
        if plan.replace:
            notes.append(tr("{n} archivos ya están en la SD con otro tamaño y se reemplazan.", n=len(plan.replace)))
        if notes:
            text = tr("Se van a pasar {n} archivos ({size}) de {g} juegos a {sd}.", n=len(plan.copies),
                      size=fmt_size(plan.bytes), g=plan.games, sd=plan.target.name) + "\n\n" + "\n\n".join(notes)
            if QMessageBox.question(self, title, text + "\n\n" + tr("¿Seguir?")) != QMessageBox.Yes:
                return
        self.timer.stop()
        self.jobs.run("Pasando a la SD", sdcopy.execute, plan, self._staging(), label="Pasar a la SD",
                      on_done=self._sent, on_error=lambda m: self._sent_failed(m))

    def _sent(self, plan) -> None:
        self.timer.start()
        skipped = tr(" ({n} ya estaban)", n=plan.already) if plan.already else ""
        self.jobs.detail.setText(tr("{n} archivos pasados a {sd}", n=len(plan.copies), sd=plan.target.name) + skipped)
        self.look(mtp=True)

    def _sent_failed(self, msg: str) -> None:
        self.timer.start()
        QMessageBox.critical(self, tr("Pasar a la SD"), msg)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
