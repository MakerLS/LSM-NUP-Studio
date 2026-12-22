"""Ventana principal: barra lateral con pestañas + páginas apiladas + barra de trabajos."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QTimer, QSettings, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPushButton, QScrollArea, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import __version__, edicion
from ..i18n import LANGS, N_, language, set_language, system_language, tr
from .pages.convert import ConvertPage
from .pages.credits import CreditsPage
from .pages.pack import PackPage
from .pages.settings import SettingsPage
from .pages.tools import ToolsPage
from .pages.tosd import ToSdPage
from .pages.unpack import UnpackPage
from .icons import ICONS, pixmap as icon_pixmap
from .rain import RainRoot
from .widgets import JobBar, app_dir

ASSETS = os.path.join(os.path.dirname(__file__), "..", "assets")


APP_NAME = "NUP Studio"


class MainWindow(QMainWindow):
    # (clave, icono, texto, clase, apartado)
    PAGES = [
        ("unpack", "unpack", N_("Extraer NUP"), UnpackPage, "switch2"),
        ("pack", "pack", N_("Crear NUP"), PackPage, "switch2"),
        ("convert", "convert", N_("Convertir a NUP"), ConvertPage, "switch1"),
        ("tools", "tools", N_("Herramientas"), ToolsPage, "tools"),
        ("tosd", "tosd", N_("Pasar a la SD"), ToSdPage, "files"),
        ("settings", "settings", N_("Ajustes"), SettingsPage, "bottom"),
        ("credits", "credits", N_("Créditos"), CreditsPage, "bottom"),
    ]
    # apartados de la barra lateral, en orden (título; None = el de abajo, tras una raya)
    SECTIONS = [
        ("switch2", "SWITCH 2"),
        ("switch1", "SWITCH 1"),
        ("files", N_("Archivos")),
        ("tools", N_("Herramientas")),
        ("publish", N_("Publicar")),
        ("bottom", None),
    ]
    SOON: set[str] = set()                   # apartados aún sin pestañas: «Próximamente»

    def __init__(self):
        super().__init__()
        # Portátil: los ajustes viven en un .ini dentro de la carpeta del programa (no en el registro)
        self.settings = QSettings(os.path.join(app_dir(), "NUPStudio.ini"), QSettings.IniFormat)
        if not self.settings.value("theme_v2"):             # 2.0: el tema Matrix, una vez (luego, el que elijas)
            self.settings.setValue("theme_v2", "1")
            self.settings.setValue("theme", "matrix")
        from . import theme
        theme.set_current(str(self.settings.value("theme", "matrix")))   # (las pestañas se crean ya con su tema)
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        icon = os.path.join(ASSETS, "app.ico")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        self.resize(1180, 820)
        self.setMinimumSize(940, 640)
        self.setAcceptDrops(True)

        rootw = RainRoot()                   # el fondo de la ventana (con la lluvia de código en el tema Matrix)
        self.root = rootw
        self.setCentralWidget(rootw)
        h = QHBoxLayout(rootw)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(240)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 14, 12, 12)
        sv.setSpacing(0)
        top = QHBoxLayout()                  # el logo (un chip) y el nombre, centrados en vertical (la versión, en
        top.setSpacing(10)                   # la barra de título de la ventana)
        self.logo = QLabel()
        top.addWidget(self.logo, 0, Qt.AlignVCenter)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        top.addWidget(brand, 0, Qt.AlignVCenter)
        top.addStretch(1)
        sv.addLayout(top)
        sv.addSpacing(14)

        self.stack = QStackedWidget()
        self.bars: list[JobBar] = []
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.pages: dict[str, QWidget] = {}
        self.nav_buttons: list[tuple[QPushButton, str]] = []
        self.PAGES = list(self.PAGES)
        for key, glyph, text, cls, after, *sec in edicion.extra_pages():     # pestañas propias de la edición
            at = [k for k, *_ in self.PAGES].index(after)
            self.PAGES.insert(at + 1, (key, glyph, text, cls, sec[0] if sec else self.PAGES[at][4]))
        order = [k for k, _t in self.SECTIONS]
        self.PAGES.sort(key=lambda p: order.index(p[4]))          # estable: dentro de cada apartado, su orden
        boxes: dict[str, QVBoxLayout] = {}

        def box(sk: str, title: str | None) -> QVBoxLayout:
            """Un recuadro por apartado: su título arriba y sus pestañas dentro."""
            f = QFrame()
            f.setObjectName("navbox")
            v = QVBoxLayout(f)
            v.setContentsMargins(6, 6, 6, 6)
            v.setSpacing(2)
            if title:
                head = QLabel(tr(title).upper())
                head.setObjectName("navhead")
                v.addWidget(head)
                v.addSpacing(2)
            if sk == "bottom":
                sv.addStretch(1)
            elif boxes:
                sv.addSpacing(10)
            sv.addWidget(f)
            boxes[sk] = v
            return v

        for sk, title in self.SECTIONS:      # los apartados vacíos (PUBLICAR en la edición pública) no salen
            if sk in self.SOON:
                v = box(sk, title)
                soon = QLabel(tr("Próximamente"))
                soon.setObjectName("navsoon")
                v.addWidget(soon)
        for i, (key, glyph, text, cls, section) in enumerate(self.PAGES):
            v = boxes.get(section)
            if v is None:
                for sk, title in self.SECTIONS:                    # en su orden, aunque se creen al vuelo
                    if sk == section:
                        v = box(sk, title)
                        break
            text = tr(text)
            b = QPushButton(f"  {text}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIconSize(QSize(20, 20))
            self.nav_buttons.append((b, glyph if glyph in ICONS else "tools"))
            self.group.addButton(b, i)
            v.addWidget(b)
            bar = JobBar()          # cada pestaña con su propia barra de progreso
            self.bars.append(bar)
            # punto en la barra lateral mientras esa pestaña tiene un trabajo en marcha
            bar.busy_changed.connect(lambda on, b=b, t=f"  {text}": b.setText(t + ("  ●" if on else "")))
            page = cls(bar, self.settings)
            self.pages[key] = page
            holder = QWidget()
            hv = QVBoxLayout(holder)
            hv.setContentsMargins(0, 0, 0, 0)
            hv.setSpacing(10)
            sc = QScrollArea()      # si la ventana se queda corta para la pestaña, deslizador en vez de recortarla
            sc.setWidgetResizable(True)
            sc.setFrameShape(QScrollArea.NoFrame)
            sc.setWidget(page)
            hv.addWidget(sc, 1)
            hv.addWidget(bar)
            self.stack.addWidget(holder)
        self.group.idClicked.connect(self.stack.setCurrentIndex)
        self.group.button(0).setChecked(True)
        # idioma del programa: en el recuadro de abajo, sobre «Ajustes», con su bandera y su nombre en su idioma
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
        bottom = boxes.get("bottom") or box("bottom", None)
        bottom.insertWidget(0, self.ui_lang)
        bottom.insertSpacing(1, 4)
        h.addWidget(side)

        main = QVBoxLayout()
        main.setContentsMargins(18, 14, 18, 14)
        main.setSpacing(10)
        main.addWidget(self.stack, 1)
        h.addLayout(main, 1)

        self.pages["settings"].theme_changed.connect(self.apply_theme)
        self.apply_theme(self.settings.value("theme", "matrix"))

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
        from . import theme
        theme.apply(QApplication.instance(), mode)
        mode = theme.current()
        c = theme.MATRIX if mode == "matrix" else theme.LIGHT if mode == "light" else theme.DARK
        tone = theme.M_ACCENT_2 if mode == "matrix" else theme.ACCENT if mode == "light" else theme.GOLD
        self.logo.setPixmap(icon_pixmap("logo", tone, 40))
        for b, name in self.nav_buttons:      # los iconos de la barra lateral, en el color del tema
            ic = QIcon()
            ic.addPixmap(icon_pixmap(name, c["muted"] if mode != "matrix" else theme.M_ACCENT_2, 20), QIcon.Normal, QIcon.Off)
            ic.addPixmap(icon_pixmap(name, "#010803" if mode == "matrix" else "#ffffff", 20), QIcon.Normal, QIcon.On)
            b.setIcon(ic)
        rain = mode == "matrix" and str(self.settings.value("rain", "true")).lower() not in ("false", "0")
        self.root.set_rain(rain, c["bg"])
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
        if os.path.isfile(p) and p.lower().endswith((".nsp", ".nsz", ".xci", ".xcz")):
            self.go("convert")
            self.pages["convert"].load([p])
            return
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


def app_dir_for_log() -> str:
    from .widgets import app_dir
    return app_dir()


def _install_error_log() -> None:
    """En el .exe no hay consola: cualquier error inesperado se guarda en NUPStudio.log (junto al .exe)
    y se muestra en pantalla, en vez de cerrarse sin decir nada."""
    import datetime
    import traceback
    from .widgets import app_dir

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        try:
            from .. import log
            log.error("Error inesperado:\n%s", text.rstrip())
        except Exception:  # noqa: BLE001
            pass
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
    from ..core.nx1.keys import KEYS_DIR
    for name in (PUBLISH_DIR, FINAL_DIR, "cache", KEYS_DIR) + ((LIBRARY_DIR,) if edicion.MOVE_TO_LIBRARY else ()):
        try:
            os.makedirs(os.path.join(app_dir(), name), exist_ok=True)
        except OSError:
            pass                                   # (carpeta de solo lectura: se avisará al usarla)
    try:                                           # MASCARAS: el marco del icono de Switch 1, para poder cambiarlo
        from ..core import masks
        masks.ensure(app_dir())
    except Exception:  # noqa: BLE001
        pass


def _update_databases(w) -> None:
    """titledb, al día en segundo plano al abrir (si hace falta: ver core/dbupdate.py)."""
    from ..core import dbupdate
    from .meta_dialog import cache_dir
    region = w.settings.value("titledb_region", "ES.es")
    QTimer.singleShot(2000, lambda: dbupdate.start(cache_dir(), region))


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
    from .. import edicion, log
    import platform
    log.info("=== %s %s · Python %s · %s · %s", edicion.NAME, __version__, platform.python_version(),
             platform.platform(), app_dir_for_log())
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    _setup_language(app)
    w = MainWindow()
    w.showMaximized()                               # siempre a pantalla completa (maximizada)
    _update_databases(w)
    if len(argv) > 1 and os.path.exists(argv[1]):   # «Abrir con…» / arrastrar sobre el .exe
        w.open_path(argv[1])
    return app.exec()
