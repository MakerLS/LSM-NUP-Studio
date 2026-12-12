"""Ventana principal: barra lateral con pestañas + páginas apiladas + barra de trabajos."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import __version__, edicion
from ..i18n import LANGS, N_, language, set_language, system_language, tr
from .pages.credits import CreditsPage
from .pages.pack import PackPage
from .pages.settings import SettingsPage
from .pages.tools import ToolsPage
from .pages.unpack import UnpackPage
from .theme import qss
from .widgets import JobBar, app_dir, muted

ASSETS = os.path.join(os.path.dirname(__file__), "..", "assets")


class MainWindow(QMainWindow):
    # (clave, icono, texto, clase) — añadir aquí nuevas pestañas
    PAGES = [
        ("unpack", "⇣", N_("Extraer NUP"), UnpackPage),
        ("pack", "⇡", N_("Crear NUP"), PackPage),
        ("tools", "⟳", N_("Herramientas"), ToolsPage),
        ("settings", "⚙", N_("Ajustes"), SettingsPage),
        ("credits", "★", N_("Créditos"), CreditsPage),
    ]

    def __init__(self):
        super().__init__()
        # Portátil: los ajustes viven en un .ini dentro de la carpeta del programa (no en el registro)
        self.settings = QSettings(os.path.join(app_dir(), "NUPStudio.ini"), QSettings.IniFormat)
        self.setWindowTitle("LSM NUP Studio")
        icon = os.path.join(ASSETS, "app.ico")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        self.resize(1180, 820)
        self.setMinimumSize(940, 640)
        self.setAcceptDrops(True)

        rootw = QWidget()
        rootw.setObjectName("root")
        self.setCentralWidget(rootw)
        h = QHBoxLayout(rootw)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(236)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 16, 12, 12)
        sv.setSpacing(4)
        brand = QLabel("◆ LSM NUP Studio")
        brand.setObjectName("brand")
        sv.addWidget(brand)
        sv.addWidget(muted(f"v{__version__}"))
        sv.addSpacing(14)

        self.stack = QStackedWidget()
        self.bars: list[JobBar] = []
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.pages: dict[str, QWidget] = {}
        self.PAGES = list(self.PAGES)
        for key, glyph, text, cls, after in edicion.extra_pages():     # pestañas propias de la edición
            self.PAGES.insert([k for k, *_ in self.PAGES].index(after) + 1, (key, glyph, text, cls))
        for i, (key, glyph, text, cls) in enumerate(self.PAGES):
            text = tr(text)
            b = QPushButton(f"  {glyph}    {text}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            sv.addWidget(b)
            if key == "settings":
                sv.insertStretch(sv.count() - 1)
            bar = JobBar()          # cada pestaña con su propia barra de progreso
            self.bars.append(bar)
            # punto en la barra lateral mientras esa pestaña tiene un trabajo en marcha
            bar.busy_changed.connect(lambda on, b=b, t=f"  {glyph}    {text}":
                                     b.setText(t + ("  ●" if on else "")))
            page = cls(bar, self.settings)
            self.pages[key] = page
            holder = QWidget()
            hv = QVBoxLayout(holder)
            hv.setContentsMargins(0, 0, 0, 0)
            hv.setSpacing(10)
            hv.addWidget(page, 1)
            hv.addWidget(bar)
            self.stack.addWidget(holder)
        self.group.idClicked.connect(self.stack.setCurrentIndex)
        self.group.button(0).setChecked(True)
        # idioma del programa: abajo, sobre «Ajustes», con su bandera y su nombre en su idioma
        from .flags import flag_icon
        self.ui_lang = QComboBox()
        self.ui_lang.setObjectName("lang")
        self.ui_lang.setToolTip(tr("Idioma del programa"))
        self.ui_lang.setIconSize(QSize(24, 16))
        self.ui_lang.setMinimumHeight(34)
        for code, name in LANGS.items():
            self.ui_lang.addItem(flag_icon(code, 16), name, code)
        self.ui_lang.setCurrentIndex(max(0, self.ui_lang.findData(language())))
        self.ui_lang.currentIndexChanged.connect(self._ui_lang)
        first_bottom = self.group.button([k for k, *_ in self.PAGES].index("settings"))   # sobre «Ajustes»
        sv.insertWidget(sv.indexOf(first_bottom), self.ui_lang)
        sv.insertSpacing(sv.indexOf(first_bottom), 6)
        h.addWidget(side)

        main = QVBoxLayout()
        main.setContentsMargins(18, 14, 18, 14)
        main.setSpacing(10)
        main.addWidget(self.stack, 1)
        h.addLayout(main, 1)

        self.pages["settings"].theme_changed.connect(self.apply_theme)
        self.apply_theme(self.settings.value("theme", "dark"))

    def _ui_lang(self):
        code = self.ui_lang.currentData()
        if code == language():
            return
        self.settings.setValue("ui_lang", code)
        self.settings.sync()
        if QMessageBox.question(self, tr("Idioma del programa"),
                                tr("El idioma cambia al reiniciar el programa. ¿Reiniciar ahora?")) == QMessageBox.Yes:
            restart_app()

    def go(self, key: str):
        idx = [k for k, *_ in self.PAGES].index(key)
        self.group.button(idx).setChecked(True)
        self.stack.setCurrentIndex(idx)

    def apply_theme(self, mode: str):
        QApplication.instance().setStyleSheet(qss(mode))
        up = getattr(self, "pages", {}).get("unpack")
        if up is not None and up.reader:          # etiquetas de códec con el color del tema
            up._fill()

    # arrastrar a cualquier parte de la ventana
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.open_path(paths[0])

    def open_path(self, p: str):
        if os.path.isdir(p):
            self.go("pack")
            self.pages["pack"].load(p)
        else:
            self.go("unpack")
            self.pages["unpack"].open(p)

    def closeEvent(self, e):
        busy = [b for b in self.bars if b.busy]
        if busy and QMessageBox.question(
                self, tr("Trabajo en curso"), tr("Hay operaciones en marcha. ¿Cancelarlas y salir?")) != QMessageBox.Yes:
            e.ignore()
            return
        for b in busy:
            b._cancel()
            if b._thread:
                b._thread.quit()
                b._thread.wait(5000)
        e.accept()


def _install_error_log() -> None:
    """En el .exe no hay consola: cualquier error inesperado se guarda en NUPStudio.log (junto al .exe)
    y se muestra en pantalla, en vez de cerrarse sin decir nada."""
    import datetime
    import traceback
    from .widgets import app_dir

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        try:
            with open(os.path.join(app_dir(), "NUPStudio.log"), "a", encoding="utf-8") as fh:
                fh.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ===\n{text}")
        except OSError:
            pass
        try:
            from PySide6.QtWidgets import QMessageBox
            if QApplication.instance():
                QMessageBox.critical(None, tr("Error inesperado"),
                                     tr("{error}\n\nDetalles guardados en NUPStudio.log (junto al programa).",
                                        error=value))
        except Exception:  # noqa: BLE001
            pass
    sys.excepthook = hook


def _ensure_folders() -> None:
    """Las carpetas de trabajo existen siempre junto al programa (aunque se borren)."""
    from ..core.archive import FINAL_DIR, PUBLISH_DIR
    from .widgets import app_dir
    # nombres anteriores (PREPARADOS / PUBLICAR): se renombran, sin copiar nada, si aún no hay de los nuevos
    for old, new in (("PREPARADOS", PUBLISH_DIR), ("PUBLICAR", FINAL_DIR)):
        o, n = os.path.join(app_dir(), old), os.path.join(app_dir(), new)
        if os.path.isdir(o) and not os.path.exists(n):
            try:
                os.rename(o, n)
            except OSError:
                pass
    from .. import edicion
    from ..core.archive import LIBRARY_DIR
    for name in (PUBLISH_DIR, FINAL_DIR, "cache") + ((LIBRARY_DIR,) if edicion.MOVE_TO_LIBRARY else ()):
        try:
            os.makedirs(os.path.join(app_dir(), name), exist_ok=True)
        except OSError:
            pass                                   # (carpeta de solo lectura: se avisará al usarla)


def _setup_language(app) -> None:
    """Idioma guardado en NUPStudio.ini; la primera vez, el de Windows (si es uno de los seis)."""
    s = QSettings(os.path.join(app_dir(), "NUPStudio.ini"), QSettings.IniFormat)
    code = s.value("ui_lang", "")
    if not code:
        code = system_language()
        s.setValue("ui_lang", code)
    set_language(code)
    # Botones y diálogos estándar de Qt (Sí/No, Abrir archivo…) en el mismo idioma
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    qt_name = {"pt": "pt_BR"}.get(language(), language())
    import PySide6
    base = os.path.dirname(PySide6.__file__)
    tr_qt = QTranslator(app)
    for d in (QLibraryInfo.path(QLibraryInfo.TranslationsPath), os.path.join(base, "translations"),
              os.path.join(base, "Qt", "translations")):
        if tr_qt.load(f"qtbase_{qt_name}", d):
            app.installTranslator(tr_qt)
            break
    QLocale.setDefault(QLocale(language()))


def restart_app() -> None:
    """Reinicia el programa (para aplicar el idioma)."""
    from PySide6.QtCore import QProcess
    wins = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMainWindow) and w.isVisible()]
    if not all(w.close() for w in wins):       # trabajo en marcha y el usuario no quiere cancelarlo
        return
    args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
    QProcess.startDetached(sys.executable, args)
    QApplication.instance().quit()


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv
    _install_error_log()
    _ensure_folders()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("LSM NUP Studio")
    _setup_language(app)
    w = MainWindow()
    w.showMaximized()                               # siempre a pantalla completa (maximizada)
    if len(argv) > 1 and os.path.exists(argv[1]):   # «Abrir con…» / arrastrar sobre el .exe
        w.open_path(argv[1])
    return app.exec()
