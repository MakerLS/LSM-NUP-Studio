"""Widgets comunes: zona de arrastre, tarjetas, visor de icono, barra de trabajos."""
from __future__ import annotations

import os
import time
import traceback
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from ..core.writer import Cancelled, Progress
from ..i18n import tr


def app_dir() -> str:
    """Carpeta del programa, calculada en cada arranque (todo va relativo a ella):
    - compilado (PyInstaller): la carpeta del .exe;
    - en desarrollo: la carpeta que contiene el paquete nupstudio/ (la de main.py)."""
    import sys
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def fmt_size(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024
    return str(n)


def fmt_time(s: float) -> str:
    s = int(max(0, s))
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def card(layout=None, name: str = "card", tone: str | None = None) -> QFrame:
    """Recuadro. tone: "red" | "gold" | "orange" → filete superior, fondo y título a juego."""
    f = QFrame()
    f.setObjectName(name)
    if tone:
        f.setProperty("tone", tone)
    if layout is not None:
        f.setLayout(layout)
    return f


def muted(text: str, wrap: bool = True) -> QLabel:
    lb = QLabel(text)
    lb.setProperty("muted", True)
    lb.setWordWrap(wrap)
    return lb


class DropZone(QFrame):
    """Zona para soltar archivos/carpetas o hacer clic y elegir."""
    picked = Signal(list)

    def __init__(self, title: str, subtitle: str, mode: str = "file",
                 file_filter: str | None = None,
                 compact: bool = False, dir_title: str | None = None):
        super().__init__()
        self.setObjectName("drop")
        self.mode = mode
        self.dir_title = dir_title
        self.file_filter = file_filter or tr("Contenedores NUP (*.nup *.nup.* *.nu?);;Todos (*)")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        big = QLabel("▣" if mode == "dir" else "⇣")
        big.setAlignment(Qt.AlignCenter)
        t = QLabel(title)
        t.setObjectName("h2")
        s = muted(subtitle, wrap=False)
        if compact:                       # una sola línea: icono · título · subtítulo
            self.setFixedHeight(64)
            big.setStyleSheet("font-size: 18pt;")
            lay = QHBoxLayout(self)
            lay.setContentsMargins(18, 6, 18, 6)
            lay.addStretch()
            lay.addWidget(big)
            lay.addSpacing(8)
            lay.addWidget(t)
            lay.addSpacing(10)
            lay.addWidget(s)
            lay.addStretch()
        else:
            self.setMinimumHeight(120)
            big.setStyleSheet("font-size: 28pt;")
            lay = QVBoxLayout(self)
            lay.setAlignment(Qt.AlignCenter)
            t.setAlignment(Qt.AlignCenter)
            s.setAlignment(Qt.AlignCenter)
            for w in (big, t, s):
                lay.addWidget(w)

    def _hot(self, on: bool) -> None:
        self.setProperty("hot", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hot(True)

    def dragLeaveEvent(self, e):
        self._hot(False)

    def dropEvent(self, e):
        self._hot(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.picked.emit(paths)

    def mousePressEvent(self, e):
        if self.mode == "dir":
            p = QFileDialog.getExistingDirectory(self, self.dir_title or tr("Elige la carpeta del dump"),
                                                 app_dir())
            if p:
                self.picked.emit([p])
        else:
            ps, _ = QFileDialog.getOpenFileNames(self, tr("Elige contenedores"), app_dir(), self.file_filter)
            if ps:
                self.picked.emit(ps)


class IconView(QLabel):
    """Muestra un icono (bytes JPEG/PNG) con esquinas suaves; admite soltar imágenes."""
    dropped = Signal(str)

    def __init__(self, size: int = 128, accept_drops: bool = False):
        super().__init__()
        self._size = size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(accept_drops)
        self.clear_icon()

    def clear_icon(self) -> None:
        self.setPixmap(QPixmap())
        self.setText(tr("sin\nicono"))
        self.setStyleSheet("border: 1px dashed #556; border-radius: 18px; color: #889;")

    def set_bytes(self, data: bytes | None) -> None:
        if not data:
            return self.clear_icon()
        pm = QPixmap()
        pm.loadFromData(data)
        if pm.isNull():
            return self.clear_icon()
        self.setStyleSheet("border-radius: 18px;")
        self.setText("")
        self.setPixmap(pm.scaled(self._size, self._size, Qt.KeepAspectRatio,
                                 Qt.SmoothTransformation))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.dropped.emit(u.toLocalFile())
                break


class CopyField(QWidget):
    """Etiqueta + valor + botón copiar."""

    def __init__(self, label: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.k = muted(label, wrap=False)
        self.k.setFixedWidth(64)
        self.v = QLabel("—")
        self.v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.v.setStyleSheet("font-family: Consolas, 'Cascadia Mono', monospace;")
        b = QPushButton("⧉")
        b.setObjectName("ghost")
        b.setToolTip(tr("Copiar"))
        b.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.v.text()))
        lay.addWidget(self.k)
        lay.addWidget(self.v, 1)
        lay.addWidget(b)

    def set(self, text: str | None) -> None:
        self.v.setText(text or "—")


# --- trabajos en segundo plano ---------------------------------------------------
def _short(x) -> str:
    """Para el registro: lo justo de cada argumento (nada de bytes ni objetos enormes)."""
    if isinstance(x, (bytes, bytearray)):
        return f"<{len(x)} bytes>"
    if isinstance(x, str):
        return repr(x if len(x) <= 200 else x[:200] + "…")
    if isinstance(x, (int, float, bool)) or x is None:
        return repr(x)
    if isinstance(x, (list, tuple)):
        if all(isinstance(i, (str, int, float, bool)) for i in x) and len(x) <= 20:
            return repr(list(x))[:300]
        return f"[{len(x)} × {type(x[0]).__name__ if x else '-'}]"
    if isinstance(x, dict):
        return "{" + ", ".join(f"{k}={_short(v)}" for k, v in list(x.items())[:12]) + "}"
    return type(x).__name__


class _Worker(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)
    cancelled_sig = Signal()

    def __init__(self, fn: Callable, *args, **kw):
        super().__init__()
        self.fn, self.args, self.kw = fn, args, kw
        self.cancel = False

    def run(self):
        from .. import log
        name = getattr(self.fn, "__qualname__", repr(self.fn))
        log.info("▶ %s(%s)", name, ", ".join([_short(a) for a in self.args] +
                                              [f"{k}={_short(v)}" for k, v in self.kw.items()]))
        t0 = time.monotonic()
        last = [None]

        def progress(p):
            if isinstance(p, tuple) and len(p) > 3 and p[3] != last[0]:      # cada fase nueva, al registro
                last[0] = p[3]
                log.info("  · %s", p[3])
            self.progress.emit(p)
        try:
            res = self.fn(*self.args, progress=progress, cancelled=lambda: self.cancel, **self.kw)
            log.info("✔ %s: terminado en %.1f s", name, time.monotonic() - t0)
            self.finished.emit(res)
        except (Cancelled, InterruptedError):
            log.info("■ %s: cancelado", name)
            self.cancelled_sig.emit()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            log.error("✖ %s: %s", name, e, exc=e)
            self.failed.emit(str(e) or e.__class__.__name__)


class JobBar(QFrame):
    """Barra de progreso de UNA pestaña: oculta mientras no haya nada que mostrar.

    Siempre visible (vacío si no hay nada en curso); al terminar deja el resultado con un
    botón ✕ para limpiarlo. Cada pestaña tiene la suya, así que al cambiar de pestaña cambia también.
    """
    busy_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.title = QLabel(tr("Listo"))
        self.title.setStyleSheet("font-weight:600;")
        self.detail = muted("", wrap=False)
        self.detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        col.addWidget(self.title)
        col.addWidget(self.bar)
        col.addWidget(self.detail)
        lay.addLayout(col, 1)
        self.cancel_btn = QPushButton(tr("Cancelar"))
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        lay.addWidget(self.cancel_btn)
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("ghost")
        self.close_btn.setToolTip(tr("Limpiar"))
        self.close_btn.clicked.connect(self._idle)
        lay.addWidget(self.close_btn, 0, Qt.AlignTop)
        self._idle()
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._t0 = 0.0

    def _idle(self):
        """Estado de reposo: el cuadro se queda, sin nada en curso."""
        self.title.setText(tr("Sin tareas en curso"))
        self.detail.setText(tr("El progreso de la operación aparecerá aquí."))
        self.bar.setValue(0)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.show()
        self.close_btn.hide()

    @property
    def busy(self) -> bool:
        return self._thread is not None

    def run(self, title: str, fn: Callable, *args, on_done: Callable | None = None,
            on_error: Callable | None = None, label: str | None = None, **kw) -> bool:
        """title: lo que se muestra al empezar (luego cambia con cada fase);
        label: nombre de la operación en el mensaje final («✔ Extraer: completado…»)."""
        if self.busy:
            return False
        self.title.setText(tr(title))
        self.detail.setText(tr("Preparando…"))
        self.bar.setValue(0)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.show()
        self.close_btn.hide()
        self._ptext = None
        self._t0 = time.monotonic()
        th = QThread()
        wk = _Worker(fn, *args, **kw)
        wk.moveToThread(th)
        th.started.connect(wk.run)
        wk.progress.connect(self._on_progress)
        self._cur = (tr(label or title), on_done, on_error)
        wk.finished.connect(self._on_finished)
        wk.failed.connect(self._on_failed)
        wk.cancelled_sig.connect(self._on_cancelled)
        self._thread, self._worker = th, wk
        self.busy_changed.emit(True)
        th.start()
        return True

    @Slot(object)
    def _on_progress(self, p):
        if isinstance(p, tuple):                        # (hecho, total[, texto[, fase]])
            done, total = p[0], p[1]
            text = p[2] if len(p) > 2 else ""
            phase = p[3] if len(p) > 3 else text
            if phase != getattr(self, "_ptext", None):  # nueva fase: velocidad/ETA desde cero
                self._ptext, self._pt0 = phase, time.monotonic()
                if len(p) > 3:
                    self.title.setText(tr(phase))        # «Extrayendo carpeta», «Creando NUP [RAW]»…
            p = Progress(total, done, started=self._pt0, current=text)
        frac = p.done / p.total if p.total else 1.0
        self.bar.setValue(int(frac * 1000))
        cur = os.path.basename(p.current) if p.current else ""
        self.detail.setText(f"{frac * 100:5.1f} %  ·  {fmt_size(p.done)} / {fmt_size(p.total)}  ·  "
                            f"{fmt_size(p.speed)}/s  ·  " + tr("quedan {t}", t=fmt_time(p.eta)) + f"  ·  {cur}")

    # (métodos del objeto: Qt los ejecuta en el hilo de la interfaz)
    @Slot(object)
    def _on_finished(self, res):
        title, ok, _err = self._cur
        self._end("✔ " + tr("{op}: completado en {t}", op=title, t=fmt_time(time.monotonic() - self._t0)), ok, res)

    @Slot(str)
    def _on_failed(self, msg):
        title, _ok, err = self._cur
        self._end(f"✖ {title}: {msg}", err, msg)

    @Slot()
    def _on_cancelled(self):
        self._end("■ " + tr("{op}: cancelado", op=self._cur[0]), None, None)

    def _end(self, text: str, cb: Callable | None, payload):
        self.title.setText(text)
        self.cancel_btn.setEnabled(False)
        self.close_btn.show()
        if text.startswith("✔"):
            self.bar.setValue(1000)
        th = self._thread
        self._thread = self._worker = None
        if th:
            th.quit()
            th.wait()
        self.busy_changed.emit(False)
        if cb:
            cb(payload)

    def _cancel(self):
        if self._worker:
            self._worker.cancel = True
            self.detail.setText(tr("Cancelando…"))


# --- llamadas asíncronas cortas (descargas, búsquedas) -----------------------------
from PySide6.QtCore import QRunnable, QThreadPool  # noqa: E402


class _Relay(QObject):
    """Vive en el hilo de la interfaz: recibe el resultado y llama al callback allí."""
    ok = Signal(object)
    err = Signal(str)

    def __init__(self, on_ok, on_err):
        super().__init__()
        self._ok, self._err = on_ok, on_err
        self.ok.connect(self._call_ok)
        self.err.connect(self._call_err)

    @Slot(object)
    def _call_ok(self, v):
        _LIVE.discard(self)
        if self._ok:
            self._ok(v)

    @Slot(str)
    def _call_err(self, m):
        _LIVE.discard(self)
        if self._err:
            self._err(m)


_LIVE: set = set()


class _Task(QRunnable):
    def __init__(self, fn, relay: _Relay):
        super().__init__()
        self.fn, self.relay = fn, relay

    def run(self):
        try:
            self.relay.ok.emit(self.fn())
        except Exception as e:  # noqa: BLE001
            self.relay.err.emit(str(e) or e.__class__.__name__)


def run_async(fn: Callable, on_ok: Callable | None = None, on_err: Callable | None = None) -> None:
    relay = _Relay(on_ok, on_err)
    _LIVE.add(relay)
    QThreadPool.globalInstance().start(_Task(fn, relay))


ALL_COLOR = "#ff8a3d"      # TODAS / AMBAS: todo de una vez (tarda mucho más)


def highlight_raw(cb, best: int = 0) -> None:
    """La opción por defecto de un desplegable (la primera, salvo que se diga otra: LZ4B en compresión, exFAT en
    tarjeta SD) destacada en dorado y negrita, en la lista y cuando está elegida. La de «generarlo todo» (TODAS), en naranja
    y negrita. Sin avisos."""
    from PySide6.QtGui import QBrush, QColor, QFont
    from .theme import gold
    f = QFont(cb.font())
    f.setBold(True)
    colors = {max(best, 0): gold()}
    for k in range(cb.count()):
        if cb.itemData(k) == "all":
            colors[k] = ALL_COLOR
    for k, col in colors.items():
        cb.setItemData(k, QBrush(QColor(col)), Qt.ForegroundRole)
        cb.setItemData(k, f, Qt.FontRole)

    def paint(i: int):
        col = colors.get(i)
        cb.setStyleSheet(f"QComboBox {{ color: {col}; font-weight: 700; }}" if col else "")
    cb.currentIndexChanged.connect(paint)
    paint(cb.currentIndex())
    # ancho fijo: el de la opción más larga en negrita (si no, cambia al elegir otra y «baila» la fila)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(f)
    widest = max((fm.horizontalAdvance(cb.itemText(k)) for k in range(cb.count())), default=40)
    cb.setSizeAdjustPolicy(cb.SizeAdjustPolicy.AdjustToContentsOnFirstShow)
    cb.setFixedWidth(widest + 56)                 # texto + márgenes + flecha del desplegable


def sd_combo() -> "QComboBox":
    """Formato de la microSD de destino: exFAT (por defecto) o FAT32 (lo de más de 4 GiB, en partes)."""
    from PySide6.QtWidgets import QComboBox
    cb = QComboBox()
    cb.addItem("exFAT", False)
    cb.addItem("FAT32", True)
    cb.setToolTip(tr("Formato de la microSD. exFAT: archivos enteros. FAT32: lo que pase de 4 GiB se guarda en "
                     "partes en SALIDA (el NUP como carpeta «….nup» con 00, 01… para N Launcher, y romfs.bin "
                     "como carpeta de partes para NX2-Flow). TUNEADOS no cambia."))
    highlight_raw(cb)                       # exFAT (la recomendada) en dorado, como RAW
    return cb


def comp_combo(default: str | None = None) -> "QComboBox":
    """Compresión del NUP que va a SALIDA: RAW, ZSTD mínima/balanceada/máxima o LZ4B. La de por defecto (LZ4B en
    Extraer, Crear y Convertir), en dorado. El NUP RAW de TUNEADOS se genera siempre."""
    from PySide6.QtWidgets import QComboBox
    from ..core.policy import ZSTD_LEVELS
    cb = QComboBox()
    cb.addItem("RAW", None)
    for _k, (lvl, label) in ZSTD_LEVELS.items():
        cb.addItem(f"ZSTD · {tr(label)}", lvl)
    cb.addItem("LZ4B", "lz4b")
    cb.addItem(tr("TODAS"), "all")
    cb.setToolTip(tr("El NUP RAW de TUNEADOS se genera siempre. A SALIDA va el NUP con la compresión elegida: "
                     "RAW, ZSTD [NUP][ZSTD][MIN|MED|MAX] (SPEC v1; el nivel solo cambia el tiempo y el tamaño) o "
                     "LZ4B [NUP][LZ4B] (extensión de NX2-Flow). TODAS: un NUP de cada."))
    highlight_raw(cb, cb.findData(default) if default else 0)
    return cb


def comp_choice(cb) -> tuple[bool, int | None, bool]:
    """(zstd, nivel zstd o None, lz4b) de lo elegido en comp_combo()."""
    d = cb.currentData()
    if d == "lz4b":
        return False, None, True
    return d is not None, d, False


def folder_combo() -> "QComboBox":
    """Tipo de carpeta que va a SALIDA: N Launcher (por defecto, en dorado: la que extrae N Launcher para
    LayeredFS), NX2-Flow (exefs + romfs.bin) o RAW (base/ updates/ dlc/)."""
    from PySide6.QtWidgets import QComboBox
    cb = QComboBox()
    cb.addItem("N Launcher", "nlauncher")
    cb.addItem("NX2-Flow", True)
    cb.addItem("RAW", False)
    cb.addItem(tr("TODAS"), "all")
    cb.setToolTip(tr("Carpeta que va a SALIDA junto al NUP. N Launcher: switch/n-launcher/<id>/game, ya extraído "
                     "para LayeredFS (Switch 1 y Switch 2; DLC en aoc/). NX2-Flow: exefs + romfs.bin + DLC en aoc/. "
                     "RAW: la carpeta tal cual (base/, updates/, dlc/). TODAS: las tres. TUNEADOS no cambia."))
    highlight_raw(cb)
    return cb


def recommended_lines() -> QWidget:
    """Encima de lo que va a SALIDA: el formato recomendado para N Launcher y para NX2-Flow, en naranja."""
    from ..core.launchers import recommended_line
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    for key in ("nlauncher", "nx2flow"):
        lb = QLabel(recommended_line(key))
        lb.setStyleSheet(f"color: {ALL_COLOR}; font-weight: 700;")
        lb.setWordWrap(True)
        lay.addWidget(lb)
    return w


class OutputRow(QWidget):
    """Lo que va a SALIDA, igual en Extraer NUP y Crear NUP:
       [✓ NUP] [compresión]   [✓ Carpeta] [tipo de carpeta]   Tarjeta SD: [exFAT/FAT32]
    Cada casilla habilita su desplegable; sin marcar, eso no se genera en SALIDA (TUNEADOS no cambia)."""
    changed = Signal()

    def __init__(self, comp_default: str | None = "lz4b"):
        super().__init__()
        from PySide6.QtWidgets import QCheckBox
        self._comp_default = comp_default              # la compresión de por defecto: LZ4B (None: RAW)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.ck_nup = QCheckBox("NUP")
        self.ck_nup.setToolTip(tr("Marcado: en SALIDA va el NUP con la compresión elegida."))
        self.cb_comp = comp_combo(comp_default)
        self.ck_dir = QCheckBox(tr("Carpeta"))
        self.ck_dir.setToolTip(tr("Marcado: en SALIDA va la carpeta del tipo elegido."))
        self.cb_dir = folder_combo()
        self.cb_sd = sd_combo()
        lay.addWidget(self.ck_nup)
        lay.addWidget(self.cb_comp)
        lay.addSpacing(10)
        lay.addWidget(self.ck_dir)
        lay.addWidget(self.cb_dir)
        lay.addSpacing(10)
        lay.addWidget(QLabel(tr("Tarjeta SD:")))
        lay.addWidget(self.cb_sd)
        for ck, cb in ((self.ck_nup, self.cb_comp), (self.ck_dir, self.cb_dir)):
            ck.toggled.connect(cb.setEnabled)
            ck.toggled.connect(lambda _on: self.changed.emit())
        for cb in (self.cb_comp, self.cb_dir, self.cb_sd):
            cb.currentIndexChanged.connect(lambda _i: self.changed.emit())
        self.reset()

    def reset(self) -> None:
        """Lo de por defecto, cada vez que se abre un NUP o una carpeta: todo marcado, LZ4B, N Launcher, exFAT."""
        for w in (self.ck_nup, self.ck_dir, self.cb_comp, self.cb_dir, self.cb_sd):
            w.blockSignals(True)
        self.ck_nup.setChecked(True)
        self.ck_dir.setChecked(True)
        for cb in (self.cb_comp, self.cb_dir, self.cb_sd):
            cb.setCurrentIndex(max(cb.findData(self._comp_default), 0) if cb is self.cb_comp and self._comp_default
                               else 0)
            cb.setEnabled(True)
        for w in (self.ck_nup, self.ck_dir, self.cb_comp, self.cb_dir, self.cb_sd):
            w.blockSignals(False)
        self.cb_comp.currentIndexChanged.emit(self.cb_comp.currentIndex())   # (su color: la de por defecto, dorada)
        self.changed.emit()

    def setEnabled(self, on: bool) -> None:  # noqa: N802
        for w in (self.ck_nup, self.ck_dir, self.cb_sd):
            w.setEnabled(on)
        self.cb_comp.setEnabled(on and self.ck_nup.isChecked())
        self.cb_dir.setEnabled(on and self.ck_dir.isChecked())

    def anything(self) -> bool:
        return self.ck_nup.isChecked() or self.ck_dir.isChecked()

    def choice(self) -> dict:
        """Argumentos para publish_from_raw_folder: formats, folders, want_nup, want_folder, fat32."""
        from ..core.pipeline import ALL_FOLDERS, ALL_FORMATS, formats_from
        if self.cb_comp.currentData() == "all":
            formats = list(ALL_FORMATS)
        else:
            zstd, zlevel, lz4b = comp_choice(self.cb_comp)
            formats = formats_from(zstd, lz4b, zlevel or 3)
        d = self.cb_dir.currentData()
        folders = list(ALL_FOLDERS) if d == "all" else [d if d == "nlauncher" else bool(d)]
        return {"formats": formats, "folders": folders, "want_nup": self.ck_nup.isChecked(),
                "want_folder": self.ck_dir.isChecked(), "fat32": bool(self.cb_sd.currentData())}
