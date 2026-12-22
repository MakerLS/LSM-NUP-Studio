"""Vista previa de lo que se va a generar en TUNEADOS y SALIDA (carpetas, nombres, tamaño y estado)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem

from ..core.archive import FILES_TAG, FINAL_DIR, NLAUNCHER_TAG, NUP_TAG, PUBLISH_DIR, RAW_FILES_TAG, bundle_name
from ..core.naming import nup_filename
from ..core.nx2flow import folder_name_for
from ..core.parts import needs_parts
from ..core.pipeline import format_tag
from ..i18n import tr
from .widgets import fmt_size

TAG_FOR_NAME = {"raw": "raw", "spec": "spec", "lz4b": "lz4b"}


class PublishPreview(QTreeWidget):
    """Lo que se va a generar en TUNEADOS y SALIDA. Lo que hubiera antes de ese Title ID se borra siempre y se
    crea de nuevo, así que no hay estados que mostrar."""

    def __init__(self):
        super().__init__()
        self.setHeaderLabels([tr("Carpeta"), tr("Contenido al extraer"), tr("Tamaño")])
        self.setRootIsDecorated(True)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QTreeWidget.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        h = self.header()
        self.setTextElideMode(Qt.ElideMiddle)      # que siempre se vea el final: «… [RAW].nup»
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        self.setColumnWidth(0, self.fontMetrics().horizontalAdvance("[NUP][ZSTD][MAX]") + 2 * self.indentation() + 12)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)

    def show_message(self, text: str) -> None:
        """En lugar de la lista: un aviso (p. ej. «No se prepara: falta el juego base»)."""
        self.clear()
        it = QTreeWidgetItem([text])
        it.setForeground(0, QColor("#ff8a3d"))
        self.addTopLevelItem(it)
        it.setFirstColumnSpanned(True)

    def refresh(self, site: str, title_id: str, title: str, version: str, raw_size: int | None, ch: dict) -> bool:
        """Rellena la vista. ch: lo elegido en la fila de salida (OutputRow.choice()).
        Devuelve False si falta un Title ID válido."""
        fat32 = ch["fat32"]
        formats = ch["formats"] if ch["want_nup"] else []
        folders = ch["folders"] if ch["want_folder"] else []
        self.clear()
        try:
            root_name = bundle_name(title_id)
        except ValueError:
            it = QTreeWidgetItem(["✖ " + tr("Falta un Title ID válido")])
            it.setForeground(0, QColor("#ff6b6b"))
            self.addTopLevelItem(it)
            it.setFirstColumnSpanned(True)
            return False
        top = QTreeWidgetItem([f"{PUBLISH_DIR}\\{root_name}"])
        self.addTopLevelItem(top)
        top.setFirstColumnSpanned(True)
        raw_name = nup_filename(title or tr("juego"), version or "", "raw")

        def add(tag: str, content: str, size: str, parent):
            it = QTreeWidgetItem([f"[{tag}]", content, size])   # el [TitleID] ya va en la fila padre
            it.setToolTip(0, bundle_name(title_id, tag))
            it.setToolTip(1, content)
            parent.addChild(it)
            return it

        def info(parent, tip: str = ""):
            it = QTreeWidgetItem(["info.txt + icon.jpg"])
            if tip:
                it.setToolTip(0, tip)
            parent.addChild(it)

        # TUNEADOS: solo el NUP en RAW (el santo grial)
        add(NUP_TAG, f"📦 {raw_name}", fmt_size(raw_size) if raw_size else "", top)
        info(top, tr("Title ID, nombre, contenido ([GAME + UPDATE vX + DLCs]), versión, editor y Build ID."))
        top.setExpanded(True)

        # SALIDA: lo que se sube. El NUP del formato elegido + carpeta para NX2-Flow (o la RAW tal cual)
        fin = QTreeWidgetItem([f"{FINAL_DIR}\\{root_name}"])
        self.addTopLevelItem(fin)
        fin.setFirstColumnSpanned(True)
        big = fat32 and bool(raw_size) and needs_parts(raw_size)
        for key, lvl in formats:
            tag = format_tag((key, lvl))
            name = nup_filename(title or tr("juego"), version or "", TAG_FOR_NAME[key])
            size = fmt_size(raw_size) if (raw_size and key == "raw") else ("< RAW" if key != "raw" else "")
            # FAT32: lo que pase de 4 GiB va en partes (el NUP como carpeta «….nup/00, 01…»)
            shown = f"📁 {name}/  (00, 01…)" if big else f"📦 {name}"
            it = add(tag, shown, size, fin)
            it.setToolTip(1, f"{name}\n" + tr("Para N Launcher.") +
                          ("  " + tr("(El mismo NUP RAW de TUNEADOS: enlace, no ocupa más.)") if key == "raw" else ""))
        gname = folder_name_for(title or "", title_id)
        for nx2flow in folders:
            if nx2flow == "nlauncher":
                rom = "romfs.bin/00, 01…" if big else "romfs.bin"
                tid_l = (title_id or "").lower()
                it = add(NLAUNCHER_TAG, f"📁 switch/n-launcher/{tid_l}/game  (exefs + {rom})", tr("≈ RAW"), fin)
                it.setToolTip(1, tr("Para N Launcher (LayeredFS, Switch 1 y Switch 2): ya extraído, como lo deja él en "
                                    "la consola: exefs/, romfs.bin (base + updates), info.txt, icon.jpg, y cada DLC en "
                                    "aoc/<índice>/ (00, 01… + .ok)."))
            elif nx2flow:
                rom = "romfs.bin/00, 01…" if big else "romfs.bin"
                it = add(FILES_TAG, f"📁 {gname}  (exefs + {rom})", tr("≈ RAW"), fin)
                it.setToolTip(1, f"{gname}/\n" + tr("Para NX2-Flow: exefs/, romfs.bin (base + updates), "
                                                    "aoc/<id>/romfs.bin (cada DLC), info.txt, icon.jpg."))
            else:
                it = add(RAW_FILES_TAG, f"📁 {gname}  (base/ updates/ dlc/)", fmt_size(raw_size) if raw_size else "",
                         fin)
                it.setToolTip(1, f"{gname}/\n" + tr("La carpeta RAW tal cual (base/, updates/, dlc/). Con FAT32, lo "
                                                    "que pase de 4 GiB va en partes 00, 01…"))
        info(fin)
        fin.setExpanded(True)
        # columna «Carpeta» al ancho de la etiqueta más larga (p. ej. [NUP][ZSTD][MAX]), con la fuente real
        fm = self.fontMetrics()
        w = max((fm.horizontalAdvance(t.child(i).text(0)) for t in (top, fin) for i in range(t.childCount())),
                default=80)
        self.setColumnWidth(0, w + 2 * self.indentation() + 20)
        return True
