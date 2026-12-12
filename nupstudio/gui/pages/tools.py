"""Pestaña «Herramientas»: convertir a LZ4B y deshacerlo (a RAW), dividir en partes y unir partes (FAT32)."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from ...core.parts import FAT32_PART_SIZE, find_parts, split_file
from ...core.naming import retag
from ...core.policy import ALL_POLICIES, LZ4B
from ...core.reader import NupReader
from ...core.sources import inputs_from_nup
from ...core.writer import Cancelled, phased, write_nup
from ...i18n import tr
from ...core.verifycache import ensure_verified
from ..widgets import JobBar, app_dir, card, fmt_size, muted


def lz4b_dest(src: str) -> str:
    """Mismo sitio que el NUP de origen, con [LZ4B] en el nombre: «Juego [v0] [RAW].nup» -> «Juego [v0] [LZ4B].nup»
    (sin etiqueta, se añade). Si es un NUP en partes, el resultado es un único .nup."""
    return retag(find_parts(src)[0], "lz4b")


def lz4b_job(src: str, dst: str, progress=None, cancelled=None):
    """NUP -> NUP LZ4B en la misma ruta. Solo eso: publicarlo, si hace falta, se hace a mano.
    El original tiene que estar verificado (si no consta, se verifica antes) y el LZ4B creado se verifica."""
    if os.path.exists(dst):
        raise FileExistsError(tr("Ya existe:\n{path}\nBórralo o muévelo antes de seguir.", path=dst))
    ensure_verified(src, None, progress, cancelled)
    with NupReader(src) as r:
        res = write_nup(dst, inputs_from_nup(r), ALL_POLICIES["lz4b"], cancelled=cancelled,
                        progress=phased(progress, tr("Creando NUP [{tag}]", tag="LZ4B")))
    try:
        ensure_verified(res.path, None, progress, cancelled, phase=tr("Verificando NUP [{tag}]", tag="LZ4B"))
    except Exception:
        os.remove(res.path)                     # creado pero dañado: no se deja como si estuviera bien
        raise
    return res


def raw_dest(src: str) -> str:
    """Deshacer LZ4B: mismo sitio, con [RAW] en el nombre: «Juego [v0] [LZ4B].nup» -> «Juego [v0] [RAW].nup»."""
    return retag(find_parts(src)[0], "raw")


def unlz4b_job(src: str, dst: str, progress=None, cancelled=None):
    """NUP LZ4B -> NUP RAW en la misma ruta. Sin pérdida: cada archivo se comprueba con su SHA-256.
    El origen se verifica antes (si no consta) y el RAW creado se verifica después."""
    if os.path.exists(dst):
        raise FileExistsError(tr("Ya existe:\n{path}\nBórralo o muévelo antes de seguir.", path=dst))
    with NupReader(src) as r:
        if not r.stats()["by_codec"][2][0]:
            raise ValueError(tr("Este NUP no tiene archivos LZ4B: no hay nada que deshacer."))
    ensure_verified(src, None, progress, cancelled)
    with NupReader(src) as r:
        res = write_nup(dst, inputs_from_nup(r), ALL_POLICIES["raw"], cancelled=cancelled,
                        progress=phased(progress, tr("Creando NUP [{tag}]", tag="RAW")))
    try:
        ensure_verified(res.path, None, progress, cancelled, phase=tr("Verificando NUP [{tag}]", tag="RAW"))
    except Exception:
        os.remove(res.path)
        raise
    return res


def join_job(first: str, dst: str, progress=None, cancelled=None):
    parts = find_parts(first)
    total = sum(os.path.getsize(p) for p in parts)
    done = 0
    tmp = dst + ".tmp"
    try:
        with open(tmp, "wb") as fo:
            for p in parts:
                with open(p, "rb") as fi:
                    while c := fi.read(8 << 20):
                        if cancelled and cancelled():
                            raise Cancelled()
                        fo.write(c)
                        done += len(c)
                        if progress:
                            progress((done, total))
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    try:                                        # el NUP unido se verifica entero
        ensure_verified(dst, None, progress, cancelled, phase=tr("Verificando NUP unido"))
    except Exception:
        os.remove(dst)                          # unido pero dañado: no se deja como si estuviera bien
        raise
    return len(parts)


def _file_row(placeholder: str, save: bool = False, filt: str = "NUP (*.nup *.nup.* *.nu?)"):
    row = QHBoxLayout()
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    b = QPushButton("…")

    def pick():
        if save:
            p, _ = QFileDialog.getSaveFileName(None, placeholder, e.text() or app_dir(), filt)
        else:
            p, _ = QFileDialog.getOpenFileName(None, placeholder, e.text() or app_dir(), filt)
        if p:
            e.setText(p)
    b.clicked.connect(pick)
    row.addWidget(e, 1)
    row.addWidget(b)
    return row, e


class ToolsPage(QWidget):
    def __init__(self, jobs: JobBar, settings):
        super().__init__()
        self.jobs = jobs
        self.settings = settings
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        t = QLabel(tr("Herramientas"))
        t.setObjectName("h1")
        root.addWidget(t)
        top = QHBoxLayout()
        top.setSpacing(12)
        root.addLayout(top)

        # --- LZ4B (aparte: no es SPEC) ---
        z = QVBoxLayout()
        z.setContentsMargins(12, 12, 12, 12)
        hz = QLabel(tr("LZ4B · casos especiales"))
        hz.setObjectName("h2")
        z.addWidget(hz)
        warn = QLabel("  " + tr("No es parte de la SPEC oficial · úsalo solo si el juego no arranca de otra forma") + "  ")
        warn.setStyleSheet("background:#ffb020; color:#111; border-radius:8px; font-weight:600; padding:3px;")
        z.addWidget(warn, 0, Qt.AlignLeft)
        z.addWidget(muted(tr(LZ4B.description) + " " + tr(
            "Mismos parámetros que el script de nx2-flow (nup_compress_lz4b.py): bloques de 64 KiB, LZ4-HC 9, "
            "ExeFS y archivos < 128 KiB en RAW. Se hace desde un NUP (RAW o Zstd), que se verifica antes; "
            "el LZ4B se crea en la misma carpeta con [LZ4B] en el nombre. Publicarlo es a mano.")))
        r5, self.lz_src = _file_row(tr("NUP de origen"))
        self.lz_out = muted("", wrap=True)
        self.lz_src.textChanged.connect(self._lz_preview)
        z.addLayout(r5)
        z.addWidget(self.lz_out)
        zr = QHBoxLayout()
        zr.addStretch()
        bz = QPushButton(tr("Convertir a LZ4B"))
        bz.clicked.connect(self.to_lz4b)
        zr.addWidget(bz)
        z.addLayout(zr)
        h3 = QLabel(tr("Deshacer LZ4B → RAW"))
        h3.setObjectName("h2")
        z.addSpacing(8)
        z.addWidget(h3)
        z.addWidget(muted(tr("Vuelve a dejar en RAW un NUP [LZ4B], sin pérdida (cada archivo se comprueba con "
                             "su SHA-256). Se crea en la misma carpeta con [RAW] en el nombre.")))
        r6, self.un_src = _file_row(tr("NUP [LZ4B] de origen"))
        self.un_out = muted("", wrap=True)
        self.un_src.textChanged.connect(self._un_preview)
        z.addLayout(r6)
        z.addWidget(self.un_out)
        ur = QHBoxLayout()
        ur.addStretch()
        bu = QPushButton(tr("Deshacer LZ4B"))
        bu.clicked.connect(self.from_lz4b)
        ur.addWidget(bu)
        z.addLayout(ur)
        z.addStretch()
        top.addWidget(card(z, tone="orange"), 1)

        # --- dividir / unir ---
        s = QVBoxLayout()
        s.setContentsMargins(12, 12, 12, 12)
        h2 = QLabel(tr("Partes para FAT32"))
        h2.setObjectName("h2")
        s.addWidget(h2)
        s.addWidget(muted(tr("FAT32 no admite archivos de 4 GiB o más. Los loaders (nx2-flow, N Launcher, "
                             "BreRun) leen el NUP directamente en partes de 4000 MiB: Juego.nup.001, .002… "
                             "Con exFAT no hace falta dividir.")))
        r3, self.sp_src = _file_row(tr("NUP a dividir, o primera parte a unir"))
        s.addLayout(r3)
        row2 = QHBoxLayout()
        self.sp_style = QComboBox()
        self.sp_style.addItem(tr("Juego.nup.001, .002… (7-Zip)"), "num")
        self.sp_style.addItem(tr("Carpeta con 00, 01… (estilo volcador)"), "folder")
        row2.addWidget(self.sp_style, 1)
        b2 = QPushButton(tr("Dividir"))
        b2.clicked.connect(self.split)
        b3 = QPushButton(tr("Unir partes"))
        b3.clicked.connect(self.join)
        row2.addWidget(b2)
        row2.addWidget(b3)
        s.addLayout(row2)
        s.addStretch()
        top.addWidget(card(s, tone="gold"), 1)
        root.addStretch()

    def _lz_preview(self, t: str):
        t = t.strip()
        try:
            self.lz_out.setText(f"→ {lz4b_dest(t)}" if t else "")
        except OSError:
            self.lz_out.setText("")

    def to_lz4b(self):
        src = self.lz_src.text().strip()
        if not src:
            return
        try:
            dst = lz4b_dest(src)
        except OSError as e:
            QMessageBox.warning(self, tr("No se puede convertir"), str(e))
            return
        if os.path.exists(dst):
            QMessageBox.warning(self, tr("Ya existe"), dst)
            return

        def done(r):
            QMessageBox.information(
                self, tr("LZ4B terminado"),
                f"{os.path.basename(r.path)}: {fmt_size(r.size)} · LZ4B {r.counts[2]} · RAW {r.counts[0]}\n\n"
                + tr("En: {path}", path=os.path.dirname(r.path)))
        self.jobs.run(tr("Creando NUP [{tag}]", tag="LZ4B"), lz4b_job, src, dst, label=tr("Convertir a LZ4B"),
                      on_done=done, on_error=lambda m: QMessageBox.critical(self, tr("Error"), m))

    def _un_preview(self, t: str):
        t = t.strip()
        try:
            self.un_out.setText(f"→ {raw_dest(t)}" if t else "")
        except OSError:
            self.un_out.setText("")

    def from_lz4b(self):
        src = self.un_src.text().strip()
        if not src:
            return
        try:
            dst = raw_dest(src)
        except OSError as e:
            QMessageBox.warning(self, tr("No se puede deshacer"), str(e))
            return
        if os.path.exists(dst):
            QMessageBox.warning(self, tr("Ya existe"), dst)
            return

        def done(r):
            QMessageBox.information(
                self, tr("RAW terminado"),
                f"{os.path.basename(r.path)}: {fmt_size(r.size)} · "
                + tr("{n} archivos en RAW", n=sum(r.counts.values())) + "\n\n"
                + tr("En: {path}", path=os.path.dirname(r.path)))
        self.jobs.run(tr("Creando NUP [{tag}]", tag="RAW"), unlz4b_job, src, dst, label=tr("Deshacer LZ4B"),
                      on_done=done, on_error=lambda m: QMessageBox.critical(self, tr("Error"), m))

    def split(self):
        src = self.sp_src.text().strip()
        if not src:
            return
        style = self.sp_style.currentData()

        def job(progress=None, cancelled=None):
            ensure_verified(src, None, progress, cancelled)      # solo se divide un NUP verificado
            return split_file(src, FAT32_PART_SIZE, style=style, cancelled=cancelled,
                              progress=lambda d, t: progress((d, t)))
        self.jobs.run(tr("Dividiendo"), job,
                      on_done=lambda ps: QMessageBox.information(self, tr("Hecho"), tr("{n} partes creadas.", n=len(ps))),
                      on_error=lambda m: QMessageBox.critical(self, tr("Error"), m))

    def join(self):
        src = self.sp_src.text().strip()
        if not src:
            return
        parts = find_parts(src)
        if len(parts) < 2:
            QMessageBox.information(self, tr("Unir"), tr("No se encontraron partes consecutivas."))
            return
        dst, _ = QFileDialog.getSaveFileName(self, tr("Guardar unido"),
                                             os.path.join(os.path.dirname(parts[0]),
                                                          os.path.basename(parts[0]).split(".nup")[0] + ".nup"),
                                             "NUP (*.nup)")
        if dst:
            self.jobs.run(tr("Uniendo {n} partes", n=len(parts)), join_job, parts[0], dst,
                          on_error=lambda m: QMessageBox.critical(self, tr("Error"), m))
