"""Pestaña «Ajustes» (se guardan con QSettings)."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from ...i18n import tr
from ..widgets import card, muted


class SettingsPage(QWidget):
    theme_changed = Signal(str)

    def __init__(self, jobs, settings):
        super().__init__()
        self.s = settings
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        t = QLabel(tr("Ajustes"))
        t.setObjectName("h1")
        root.addWidget(t)
        two = QHBoxLayout()
        two.setSpacing(12)
        root.addLayout(two)
        form = QFormLayout()
        form.setContentsMargins(16, 16, 16, 16)
        self.theme = QComboBox()
        self.theme.addItem("Matrix", "matrix")
        self.theme.addItem(tr("Oscuro"), "dark")
        self.theme.addItem(tr("Claro"), "light")
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.value("theme", "matrix"))))
        self.theme.currentIndexChanged.connect(self._theme)
        form.addRow(tr("Tema"), self.theme)
        self.rain = QCheckBox(tr("Lluvia de código en el fondo (tema Matrix)"))
        self.rain.setChecked(str(settings.value("rain", "true")).lower() not in ("false", "0"))
        self.rain.toggled.connect(self._rain)
        form.addRow("", self.rain)
        self.lang = QComboBox()
        for tag, name in [("es", tr("Español")), ("en-us", tr("Inglés (EE. UU.)")), ("ja", tr("Japonés")),
                          ("fr", tr("Francés")), ("de", tr("Alemán")), ("it", tr("Italiano")),
                          ("pt-br", tr("Portugués (BR)"))]:
            self.lang.addItem(name, tag)
        idx = self.lang.findData(settings.value("title_lang", "es"))
        self.lang.setCurrentIndex(max(0, idx))
        self.lang.currentIndexChanged.connect(lambda: self.s.setValue("title_lang", self.lang.currentData()))
        form.addRow(tr("Idioma de los títulos"), self.lang)
        two.addWidget(card(form, tone="red"), 1)

        # --- búsqueda de metadatos ---
        mf = QFormLayout()
        mf.setContentsMargins(16, 16, 16, 16)
        h = QLabel(tr("Búsqueda de metadatos"))
        h.setObjectName("h2")
        mf.addRow(h)
        self.country = QComboBox()
        for code, lang, name in [("ES", "es", tr("España (español)")), ("GB", "en", tr("Reino Unido (inglés)")),
                                 ("FR", "fr", tr("Francia (francés)")), ("DE", "de", tr("Alemania (alemán)")),
                                 ("IT", "it", tr("Italia (italiano)")), ("PT", "pt", tr("Portugal (portugués)"))]:
            self.country.addItem(name, (code, lang))
        cur = settings.value("eshop_country", "ES")
        codes = [self.country.itemData(i)[0] for i in range(self.country.count())]
        self.country.setCurrentIndex(codes.index(cur) if cur in codes else 0)
        self.country.currentIndexChanged.connect(self._country)
        mf.addRow(tr("eShop de Nintendo"), self.country)
        self.sgdb = QLineEdit(settings.value("sgdb_key", ""))
        self.sgdb.setEchoMode(QLineEdit.Password)
        self.sgdb.setPlaceholderText(tr("opcional · steamgriddb.com → Preferencias → API"))
        self.sgdb.textChanged.connect(lambda v: self.s.setValue("sgdb_key", v.strip()))
        mf.addRow(tr("Clave SteamGridDB"), self.sgdb)
        self.covers = QCheckBox(tr("Carátulas para NX2-Flow (icono, nombre y editor)"))
        self.covers.setToolTip(tr("Al pasar a la SD para NX2-Flow, se compone la portada y la caja del juego con el "
                                  "icono en grande, el nombre y el editor, y se ponen en nx2-flow\\covers de la SD."))
        self.covers.setChecked(str(settings.value("nx2flow_covers", "true")).lower() not in ("false", "0"))
        self.covers.toggled.connect(lambda on: self.s.setValue("nx2flow_covers", "true" if on else "false"))
        mf.addRow(tr("NX2-Flow"), self.covers)
        trow = QHBoxLayout()
        self.tdb_lbl = muted("")
        btd = QPushButton(tr("Descargar / actualizar titledb"))
        btd.clicked.connect(self._titledb)
        trow.addWidget(btd)
        trow.addWidget(self.tdb_lbl, 1)
        mf.addRow(tr("titledb (otras fuentes)"), trow)
        mf.addRow("", muted(tr("titledb pesa ~90 MB al descargar; se guarda un índice pequeño. "
                               "Casi completo para Switch 1, pero con pocos juegos de Switch 2.")))
        mf.addRow("", muted(tr("Al abrir el programa, titledb se pone al día solo (si tiene más de una semana), "
                               "en segundo plano.")))
        two.addWidget(card(mf, tone="gold"), 1)
        self.jobs = jobs
        self._tdb_status()
        from ... import edicion
        if edicion.MOVE_TO_LIBRARY:
            lf = QFormLayout()
            lf.setContentsMargins(16, 16, 16, 16)
            h = QLabel(tr("Carpeta final"))
            h.setObjectName("h2")
            lf.addRow(h)
            row = QHBoxLayout()
            self.lib = QLineEdit()
            self.lib.setReadOnly(True)
            row.addWidget(self.lib, 1)
            b = QPushButton(tr("Elegir…"))
            b.clicked.connect(self._pick_library)
            row.addWidget(b)
            b = QPushButton(tr("Por defecto"))
            b.clicked.connect(lambda: self._set_library(""))
            row.addWidget(b)
            lf.addRow(tr("Juegoteca"), row)
            lf.addRow("", muted(tr("Cuando un juego termina de publicarse, se borra lo suyo de SALIDA y su carpeta de "
                                   "TUNEADOS (la copia con el NUP RAW) se mueve aquí. Por defecto: JUEGOTEKA, junto al "
                                   "programa.")))
            root.addWidget(card(lf, tone="orange"))
            self._set_library(settings.value("juegoteka_dir", "") or "")
        root.addStretch()

    def _set_library(self, path: str):
        from ...core.archive import library_root
        from ..widgets import app_dir
        self.s.setValue("juegoteka_dir", path)
        self.lib.setText(library_root(app_dir(), path))

    def _pick_library(self):
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, tr("Juegoteca"), self.lib.text())
        if d:
            import os
            self._set_library(os.path.normpath(d))

    def _country(self):
        code, lang = self.country.currentData()
        self.s.setValue("eshop_country", code)
        self.s.setValue("eshop_lang", lang)
        self.s.setValue("titledb_region", f"{code}.{lang}")
        self._tdb_status()

    def showEvent(self, e):  # noqa: N802  (al abrir el programa se pone al día solo: la fecha puede cambiar)
        self._tdb_status()
        super().showEvent(e)

    def _tdb_status(self):
        import os
        import time
        from ...core.metasearch import titledb_cache_path
        from ..meta_dialog import cache_dir
        p = titledb_cache_path(cache_dir(), self.s.value("titledb_region", "ES.es"))
        self.tdb_lbl.setText(tr("Actualizado: {fecha}",
                                fecha=time.strftime('%d/%m/%Y', time.localtime(os.path.getmtime(p))))
                             if os.path.exists(p) else tr("No descargado"))

    def _titledb(self):
        from ...core.metasearch import titledb_update
        from ..meta_dialog import cache_dir
        region = self.s.value("titledb_region", "ES.es")
        self.jobs.run(tr("Descargando titledb ({region})", region=region), titledb_update, cache_dir(), region,
                      on_done=lambda n: (self._tdb_status(),
                                         self.tdb_lbl.setText(self.tdb_lbl.text() + " · " +
                                                              tr("{n} títulos", n=f"{n:,}"))))

    def _rain(self, on: bool):
        self.s.setValue("rain", "true" if on else "false")
        self.theme_changed.emit(self.theme.currentData())

    def _theme(self):
        v = self.theme.currentData()
        self.s.setValue("theme", v)
        self.theme_changed.emit(v)

